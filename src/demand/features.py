"""Calendar features, Ontario statutory holidays, and lag features for day-ahead forecasting."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd


def _easter(y: int) -> date:  # Anonymous Gregorian algorithm
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    return date(y, month, (h + l_ - 7 * m + 114) % 31 + 1)


def _nth_weekday(y: int, m: int, weekday: int, n: int) -> date:
    d = date(y, m, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _observed(d: date) -> date:  # weekend holidays are observed on Monday
    return d + timedelta(days={5: 2, 6: 1}.get(d.weekday(), 0))


def ontario_holidays(year: int) -> set[date]:
    """Ontario statutory holidays (Employment Standards Act), plus the Civic Holiday, which most businesses observe."""
    may25 = date(year, 5, 25)
    xmas, boxing = date(year, 12, 25), date(year, 12, 26)
    if xmas.weekday() == 5:
        xmas_obs, boxing_obs = date(year, 12, 27), date(year, 12, 28)
    elif xmas.weekday() == 6:
        xmas_obs, boxing_obs = date(year, 12, 26), date(year, 12, 27)
    else:
        xmas_obs, boxing_obs = xmas, _observed(boxing) if boxing.weekday() != 5 else date(year, 12, 28)
    return {
        _observed(date(year, 1, 1)),
        _nth_weekday(year, 2, 0, 3),                       # Family Day
        _easter(year) - timedelta(days=2),                 # Good Friday
        may25 - timedelta(days=(may25.weekday() - 0) % 7),  # Victoria Day: Monday before May 25
        _observed(date(year, 7, 1)),                       # Canada Day
        _nth_weekday(year, 8, 0, 1),                       # Civic Holiday
        _nth_weekday(year, 9, 0, 1),                       # Labour Day
        _nth_weekday(year, 10, 0, 2),                      # Thanksgiving
        xmas_obs, boxing_obs,
    }


FEATURES = ["hour", "dow", "month", "doy", "is_holiday", "is_weekend", "lag_24", "lag_48", "lag_168",
            "mean_24_lag24", "max_24_lag24", "last_known"]


def add_features(s: pd.DataFrame) -> pd.DataFrame:
    """s has columns ts, ontario_mw (hourly, complete). Every lag is >= 24 h, so tomorrow can be forecast at midnight."""
    df = s[["ts", "ontario_mw"]].copy().sort_values("ts").reset_index(drop=True)
    years = range(df["ts"].dt.year.min(), df["ts"].dt.year.max() + 2)
    hol = set().union(*(ontario_holidays(y) for y in years))
    df["hour"], df["dow"], df["month"] = df["ts"].dt.hour, df["ts"].dt.dayofweek, df["ts"].dt.month
    df["doy"] = df["ts"].dt.dayofyear
    df["is_holiday"] = df["ts"].dt.date.isin(hol).astype(int)
    df["is_weekend"] = (df["dow"] >= 5).astype(int)
    y = df["ontario_mw"]
    df["lag_24"], df["lag_48"], df["lag_168"] = y.shift(24), y.shift(48), y.shift(168)
    df["mean_24_lag24"] = y.shift(24).rolling(24).mean()
    df["max_24_lag24"] = y.shift(24).rolling(24).max()
    # the most recent value known at forecast time (midnight): yesterday's 23:00 hour, the same for all 24 hours
    at23 = pd.Series(y.where(df["ts"].dt.hour == 23).values, index=df["ts"].dt.normalize()).dropna()
    df["last_known"] = (df["ts"].dt.normalize() - pd.Timedelta(days=1)).map(at23[~at23.index.duplicated()])
    return df


def future_frame(history: pd.DataFrame, day: pd.Timestamp) -> pd.DataFrame:
    """Feature rows for the 24 hours of `day`, built only from history before it."""
    hours = pd.DataFrame({"ts": pd.date_range(day, periods=24, freq="60min"), "ontario_mw": float("nan")})
    both = pd.concat([history[["ts", "ontario_mw"]], hours], ignore_index=True)
    return add_features(both).tail(24).reset_index(drop=True)
