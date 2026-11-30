"""Read IESO hourly demand reports (reports-public.ieso.ca/public/Demand/PUB_Demand_YYYY.csv).

File layout: a few comment lines starting with '\\\\' (and sometimes '---'), then
    Date,Hour,Market Demand,Ontario Demand
Hour is 1-24 and is the hour ENDING, in Eastern Standard Time all year (IESO does not shift for daylight saving).
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

COLUMNS = {"Date": "date", "Hour": "hour", "Market Demand": "market_mw", "Ontario Demand": "ontario_mw"}


def read_report(source: str | Path | io.IOBase, source_name: str | None = None) -> pd.DataFrame:
    """Parse one IESO demand CSV into raw rows. Keeps every row as-is (cleaning happens later)."""
    text = Path(source).read_text() if isinstance(source, (str, Path)) else source.read()
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Date,Hour"))
    df = pd.read_csv(io.StringIO("\n".join(lines[start:])))
    df = df.rename(columns=COLUMNS)[list(COLUMNS.values())]
    df["source_file"] = source_name or (Path(source).name if isinstance(source, (str, Path)) else "upload")
    return df


def read_reports(paths: list[str | Path]) -> pd.DataFrame:
    return pd.concat([read_report(p) for p in sorted(paths)], ignore_index=True)
