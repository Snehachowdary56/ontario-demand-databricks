"""Synthetic Ontario-like demand in the IESO file format, for tests (real data is not committed)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from demand.features import ontario_holidays


def series(start="2023-01-01", end="2025-12-31 23:00", seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range(start, end, freq="60min")
    h, doy, dow = ts.hour.values, ts.dayofyear.values, ts.dayofweek.values
    hol = set().union(*(ontario_holidays(y) for y in range(ts.year.min(), ts.year.max() + 1)))
    daily = 1500 * np.sin((h - 6) / 24 * 2 * np.pi) + 700 * np.exp(-((h - 18) ** 2) / 6)
    season = 1800 * np.cos((doy - 20) / 365 * 2 * np.pi) ** 2 + 1500 * np.exp(-((doy - 200) ** 2) / 600)
    week = np.where(dow >= 5, -1200, 0) + np.where(pd.Index(ts.date).isin(hol), -1300, 0)
    weather = np.repeat(rng.normal(0, 500, len(ts) // 24 + 1), 24)[: len(ts)]
    y = 14500 + daily + season + week + weather + rng.normal(0, 120, len(ts))
    return pd.DataFrame({"ts": ts, "ontario_mw": y.round(), "market_mw": (y + 3000).round()})


def ieso_csv(s: pd.DataFrame, year: int) -> str:
    x = s[s["ts"].dt.year == year]
    body = "\n".join(f"{t:%Y-%m-%d},{t.hour + 1},{int(m)},{int(o)}" for t, o, m in zip(x["ts"], x["ontario_mw"], x["market_mw"]))
    return f"---\n\\\\Hourly Demand Report,,,\n\\\\Created at 2026-01-31 07:30:13,,,\n\\\\For {year},,,\nDate,Hour,Market Demand,Ontario Demand\n{body}\n"
