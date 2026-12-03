import io
from datetime import date

import numpy as np
import pandas as pd
import pytest

from demand.assistant import DemandAssistant
from demand.clean import clean, to_timestamp
from demand.features import FEATURES, add_features, ontario_holidays
from demand.forecast import backtest, forecast_next_day
from demand.ieso import read_report
from synthetic import ieso_csv, series


@pytest.fixture(scope="module")
def s():
    return series()


def test_parse_skips_comment_lines(s):
    raw = read_report(io.StringIO(ieso_csv(s, 2024)), "PUB_Demand_2024.csv")
    assert list(raw.columns) == ["date", "hour", "market_mw", "ontario_mw", "source_file"]
    assert len(raw) == 366 * 24 and raw["hour"].between(1, 24).all()


def test_hour_ending_becomes_hour_beginning():
    ts = to_timestamp(pd.DataFrame({"date": ["2025-01-01", "2025-01-01"], "hour": [1, 24]}))
    assert list(ts) == [pd.Timestamp("2025-01-01 00:00"), pd.Timestamp("2025-01-01 23:00")]


def test_clean_counts_every_fix(s):
    raw = read_report(io.StringIO(ieso_csv(s, 2024)), "a.csv")
    raw = pd.concat([raw, raw.iloc[:5].assign(source_file="b.csv")])            # 5 duplicate hours
    raw = raw.drop(index=raw.index[100:103])                                     # 3 missing hours
    raw.loc[raw.index[200], "ontario_mw"] = 0                                    # 1 non-positive
    raw.loc[raw.index[300], "ontario_mw"] = 90000                                # 1 spike
    out, q = clean(raw)
    assert q["duplicate_hours"] == 5 and q["missing_hours_inserted"] == 3
    assert q["non_positive_values"] == 1 and q["spikes_removed"] == 1
    assert q["values_still_missing"] == 0 and len(out) == 366 * 24
    assert out["ts"].is_monotonic_increasing and not out["ts"].duplicated().any()
    assert out["is_filled"].sum() == q["values_filled"] >= 5


def test_heat_wave_is_not_treated_as_spikes(s):
    raw = read_report(io.StringIO(ieso_csv(s, 2024)), "a.csv")
    hot = raw.index[(raw["date"] >= "2024-07-10") & (raw["date"] <= "2024-07-12") & raw["hour"].between(12, 20)]
    raw.loc[hot, "ontario_mw"] += 4000                                           # 3 days of +4,000 MW afternoons
    _, q = clean(raw)
    assert q["spikes_removed"] == 0


def test_ontario_holidays_2025():
    h = ontario_holidays(2025)
    for d in ["2025-01-01", "2025-02-17", "2025-04-18", "2025-05-19", "2025-07-01", "2025-08-04", "2025-09-01",
              "2025-10-13", "2025-12-25", "2025-12-26"]:
        assert date.fromisoformat(d) in h


def test_features_use_only_past_data(s):
    f = add_features(s.head(400))
    row = f.iloc[300]
    assert row["lag_24"] == s["ontario_mw"].iloc[276] and row["lag_168"] == s["ontario_mw"].iloc[132]
    assert set(FEATURES) <= set(f.columns)
    day = f[f["ts"].dt.date == date(2023, 1, 10)]
    assert (day["last_known"] == s.loc[s["ts"] == "2023-01-09 23:00", "ontario_mw"].item()).all()


def test_backtest_beats_baselines(s):
    _, sc = backtest(s, "2025-01-01")
    assert sc["test_hours"] == 365 * 24
    assert sc["model"]["mae_mw"] < sc["baseline_yesterday"]["mae_mw"]
    assert sc["model"]["mae_mw"] < sc["baseline_last_week"]["mae_mw"]
    assert 0 <= sc["daily_peak"]["peak_hour_within_1h_pct"] <= 100


def test_next_day_forecast_has_24_hours(s):
    fc = forecast_next_day(s.head(24 * 400))
    assert len(fc) == 24 and fc["ts"].iloc[0] == pd.Timestamp("2024-02-05")
    partial = s.head(24 * 400 + 10)                                              # last day incomplete
    assert forecast_next_day(partial)["ts"].iloc[0] == pd.Timestamp("2024-02-05")


def test_assistant_answers_from_data(s):
    a = DemandAssistant(s, forecast_next_day(s.head(24 * 400)))
    x = s[s["ts"].dt.date == date(2025, 7, 15)]
    ans = a.ask("What was the peak on 2025-07-15?")
    assert ans.tool == "daily_peak" and f"{x['ontario_mw'].max():,.0f}" in ans.text
    assert a.ask("Monthly summary for July 2025").tool == "monthly_summary"
    assert a.ask("top 3 busiest days in 2024").rows.__len__() == 3
    assert a.ask("forecast for 2024-02-05").tool == "forecast_for_day"
    assert a.ask("What is the electricity price?").tool is None                   # out of scope: no guessing


def test_assistant_rejects_bad_llm_output(s):
    a = DemandAssistant(s, llm=lambda p: '{"tool": "drop_table", "args": {}}')
    assert a.ask("peak on 2025-01-10").tool == "daily_peak"                       # falls back to approved parser
    a2 = DemandAssistant(s, llm=lambda p: "not json")
    assert a2.ask("peak on 2025-01-10").tool == "daily_peak"
    a3 = DemandAssistant(s, llm=lambda p: '{"tool": "daily_peak", "args": {"day": "2025-01-10"}}')
    assert a3.ask("anything").tool == "daily_peak"


# ---- monitoring ----
from datetime import datetime, timezone
from demand.monitor import check_run, raise_if_critical, to_rows

_OK = {"raw_rows": 1000, "last_hour": "2026-12-02 22:00", "values_still_missing": 0,
       "missing_hours_inserted": 1, "spikes_removed": 0, "unparseable_rows": 0}
_NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


def test_healthy_run_has_no_alerts():
    alerts = check_run(_OK, {"raw_rows": 990}, now=_NOW)
    assert alerts == []
    raise_if_critical(alerts)          # does not raise


def test_stale_data_is_critical_and_fails_the_job():
    alerts = check_run({**_OK, "last_hour": "2026-11-28 00:00"}, now=_NOW)
    assert [a.rule for a in alerts] == ["freshness"] and alerts[0].severity == "critical"
    with pytest.raises(RuntimeError, match="freshness"):
        raise_if_critical(alerts)


def test_warnings_are_logged_but_do_not_fail():
    alerts = check_run({**_OK, "missing_hours_inserted": 10, "spikes_removed": 8}, now=_NOW)
    assert {a.rule for a in alerts} == {"missing_hours", "spikes"}
    assert all(a.severity == "warning" for a in alerts)
    raise_if_critical(alerts)
    assert to_rows(alerts, "2026-12-03T12:00:00")[0]["run_at"] == "2026-12-03T12:00:00"


def test_row_drop_and_unfilled_gaps_are_critical():
    alerts = check_run({**_OK, "raw_rows": 800, "values_still_missing": 12}, {"raw_rows": 1000}, now=_NOW)
    assert {a.rule for a in alerts if a.severity == "critical"} == {"row_drop", "unfilled_gaps"}
