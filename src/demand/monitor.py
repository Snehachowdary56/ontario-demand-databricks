"""Monitoring: check each pipeline run's quality report against thresholds and raise alerts.

The ingest notebook logs every run to `data_quality_runs`. This module decides whether that run is healthy:
each rule returns an alert with a severity. Any "critical" alert fails the daily job, and Databricks emails
the address set for the job (see databricks.yml), so a problem is caught before the dashboard is refreshed.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone

import pandas as pd

DEFAULT_THRESHOLDS = {
    "max_hours_behind": 48,        # freshness: latest clean hour must be within 2 days of the run
    "max_missing_hours": 6,        # completeness: more inserted hours than this in one run is unusual
    "max_still_missing": 0,        # completeness: gaps too long to fill (over 6 hours) are never OK
    "max_spikes": 5,               # validity: a burst of removed spikes points to a bad source file
    "max_unparseable_rows": 0,     # integrity: rows with unreadable dates mean the file format changed
    "max_row_drop_pct": 5.0,       # volume: raw rows fell sharply compared with the previous run
}


@dataclass
class Alert:
    rule: str
    severity: str      # "critical" fails the job; "warning" is logged only
    value: float
    threshold: float
    message: str


def check_run(quality: dict, previous: dict | None = None, now: datetime | None = None,
              thresholds: dict | None = None) -> list[Alert]:
    """Return the alerts for one run. `quality` is the report from clean(); `previous` is the last logged run."""
    t = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    now = now or datetime.now(timezone.utc)
    alerts: list[Alert] = []

    def add(rule, severity, value, threshold, message):
        alerts.append(Alert(rule, severity, float(value), float(threshold), message))

    last = pd.Timestamp(quality["last_hour"])
    last = last.tz_localize("UTC") if last.tzinfo is None else last
    behind = (pd.Timestamp(now) - last).total_seconds() / 3600
    if behind > t["max_hours_behind"]:
        add("freshness", "critical", round(behind, 1), t["max_hours_behind"],
            f"Latest clean hour is {behind:.0f} hours old; the IESO refresh may have failed.")

    if quality.get("values_still_missing", 0) > t["max_still_missing"]:
        add("unfilled_gaps", "critical", quality["values_still_missing"], t["max_still_missing"],
            "Some hours are missing for more than 6 hours in a row and could not be filled.")
    if quality.get("missing_hours_inserted", 0) > t["max_missing_hours"]:
        add("missing_hours", "warning", quality["missing_hours_inserted"], t["max_missing_hours"],
            "More missing hours than usual were inserted and filled.")
    if quality.get("spikes_removed", 0) > t["max_spikes"]:
        add("spikes", "warning", quality["spikes_removed"], t["max_spikes"],
            "Many isolated spikes were removed; check the source file.")
    if quality.get("unparseable_rows", 0) > t["max_unparseable_rows"]:
        add("unparseable_rows", "critical", quality["unparseable_rows"], t["max_unparseable_rows"],
            "Rows with unreadable dates or hours; the file format may have changed.")

    if previous and previous.get("raw_rows"):
        drop = 100 * (previous["raw_rows"] - quality["raw_rows"]) / previous["raw_rows"]
        if drop > t["max_row_drop_pct"]:
            add("row_drop", "critical", round(drop, 1), t["max_row_drop_pct"],
                f"Raw rows fell {drop:.1f}% compared with the previous run; a file may be missing.")
    return alerts


def to_rows(alerts: list[Alert], run_at: str) -> list[dict]:
    """Rows for the `data_quality_alerts` table (one per alert)."""
    return [{"run_at": run_at, **asdict(a)} for a in alerts]


def raise_if_critical(alerts: list[Alert]) -> None:
    """Fail the job (so Databricks sends the failure email) when any alert is critical."""
    critical = [a for a in alerts if a.severity == "critical"]
    if critical:
        raise RuntimeError("Data quality check failed: " + "; ".join(f"{a.rule}: {a.message}" for a in critical))
