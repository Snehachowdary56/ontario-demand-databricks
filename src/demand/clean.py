"""Turn raw IESO rows into one clean, complete hourly series, and count every fix."""
from __future__ import annotations

import numpy as np
import pandas as pd


def to_timestamp(df: pd.DataFrame) -> pd.Series:
    """Hour-ending 1-24 (EST) -> hour-beginning timestamp, e.g. 2025-01-01 hour 1 -> 2025-01-01 00:00."""
    return pd.to_datetime(df["date"], errors="coerce") + pd.to_timedelta(pd.to_numeric(df["hour"], errors="coerce") - 1, unit="h")


def clean(raw: pd.DataFrame, low_mw: float = 5000, high_mw: float = 35000, max_jump: float = 3000) -> tuple[pd.DataFrame, dict]:
    """Returns (hourly series, quality report).

    Steps: parse times -> drop unparseable rows -> drop duplicate hours (keep the latest file's value) ->
    mark non-positive, out-of-range or isolated spike values as missing -> insert missing hours -> fill short gaps by interpolation.
    Each output row says whether its value was measured or filled.
    """
    q = {"raw_rows": int(len(raw))}
    df = raw.copy()
    df["ts"] = to_timestamp(df)
    df["ontario_mw"] = pd.to_numeric(df["ontario_mw"], errors="coerce")
    df["market_mw"] = pd.to_numeric(df["market_mw"], errors="coerce")
    bad_time = df["ts"].isna()
    q["unparseable_rows"] = int(bad_time.sum())
    df = df[~bad_time].sort_values(["ts", "source_file"])

    dup = df.duplicated("ts", keep="last")
    q["duplicate_hours"] = int(dup.sum())
    df = df[~dup].set_index("ts")

    nonpos = df["ontario_mw"].notna() & (df["ontario_mw"] <= 0)
    q["non_positive_values"] = int(nonpos.sum())
    df.loc[nonpos, "ontario_mw"] = np.nan

    # Spikes: values outside Ontario's physical range, or a single hour that jumps away from BOTH neighbours by
    # more than max_jump MW in the same direction. Real ramps stay under ~2,100 MW/hour (2023-2026 data), and
    # heat waves raise many hours together, so genuine peaks are never removed.
    y = df["ontario_mw"]
    up, down = y - y.shift(1), y - y.shift(-1)
    isolated = ((up > max_jump) & (down > max_jump)) | ((up < -max_jump) & (down < -max_jump))
    spikes = (y < low_mw) | (y > high_mw) | isolated
    q["spikes_removed"] = int(spikes.sum())
    df.loc[spikes, "ontario_mw"] = np.nan

    full = pd.date_range(df.index.min(), df.index.max(), freq="60min")
    q["missing_hours_inserted"] = int(len(full) - len(df))
    df = df.reindex(full)
    q["null_values"] = int(df["ontario_mw"].isna().sum()) - q["missing_hours_inserted"] - q["non_positive_values"] - q["spikes_removed"]

    df["is_filled"] = df["ontario_mw"].isna()
    df["ontario_mw"] = df["ontario_mw"].interpolate(limit=6, limit_direction="both")
    df["market_mw"] = df["market_mw"].interpolate(limit=6, limit_direction="both")
    q["values_filled"] = int((df["is_filled"] & df["ontario_mw"].notna()).sum())
    q["values_still_missing"] = int(df["ontario_mw"].isna().sum())
    df = df.dropna(subset=["ontario_mw"])

    out = df.rename_axis("ts").reset_index()[["ts", "ontario_mw", "market_mw", "is_filled"]]
    q.update(clean_rows=int(len(out)), first_hour=str(out["ts"].min()), last_hour=str(out["ts"].max()),
             fixes_total=q["duplicate_hours"] + q["non_positive_values"] + q["spikes_removed"] + q["values_filled"])
    return out, q
