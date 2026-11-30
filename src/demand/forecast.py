"""Day-ahead demand forecast, back-tested against simple baselines on a held-out year."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from demand.features import FEATURES, add_features, future_frame


def model() -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, random_state=42)


def _metrics(actual: pd.Series, pred: pd.Series) -> dict:
    err = pred - actual
    return {"mae_mw": float(err.abs().mean()), "mape_pct": float((err.abs() / actual).mean() * 100),
            "rmse_mw": float(np.sqrt((err ** 2).mean()))}


def backtest(series: pd.DataFrame, test_start: str) -> tuple[pd.DataFrame, dict]:
    """Train on everything before test_start, score every hour after it.

    Baselines: same hour yesterday (lag 24) and same hour last week (lag 168).
    Also scores the daily peak: peak MW error and whether the peak hour was within 1 hour.
    """
    f = add_features(series).dropna(subset=FEATURES)
    train, test = f[f["ts"] < test_start], f[f["ts"] >= test_start].copy()
    m = model().fit(train[FEATURES], train["ontario_mw"])
    test["forecast_mw"] = m.predict(test[FEATURES])
    scores = {"train_hours": int(len(train)), "test_hours": int(len(test)), "test_start": test_start,
              "test_end": str(test["ts"].max()),
              "model": _metrics(test["ontario_mw"], test["forecast_mw"]),
              "baseline_yesterday": _metrics(test["ontario_mw"], test["lag_24"]),
              "baseline_last_week": _metrics(test["ontario_mw"], test["lag_168"])}
    best_base = min(scores["baseline_yesterday"]["mae_mw"], scores["baseline_last_week"]["mae_mw"])
    scores["mae_improvement_vs_best_baseline_pct"] = float(100 * (1 - scores["model"]["mae_mw"] / best_base))

    test["day"] = test["ts"].dt.date
    g = test.groupby("day")
    ia, ifc = g["ontario_mw"].idxmax(), g["forecast_mw"].idxmax()
    pk = pd.DataFrame({"actual_peak_mw": g["ontario_mw"].max(), "forecast_peak_mw": g["forecast_mw"].max(),
                       "actual_peak_hour": test.loc[ia.values, "hour"].values,
                       "forecast_peak_hour": test.loc[ifc.values, "hour"].values})
    scores["daily_peak"] = {
        "days": int(len(pk)),
        "peak_mae_mw": float((pk["forecast_peak_mw"] - pk["actual_peak_mw"]).abs().mean()),
        "peak_mape_pct": float(((pk["forecast_peak_mw"] - pk["actual_peak_mw"]).abs() / pk["actual_peak_mw"]).mean() * 100),
        "peak_hour_within_1h_pct": float(((pk["forecast_peak_hour"] - pk["actual_peak_hour"]).abs() <= 1).mean() * 100)}
    return test[["ts", "ontario_mw", "forecast_mw", "lag_24", "lag_168"]], scores


def fit_full(series: pd.DataFrame) -> HistGradientBoostingRegressor:
    f = add_features(series).dropna(subset=FEATURES)
    return model().fit(f[FEATURES], f["ontario_mw"])


def forecast_next_day(series: pd.DataFrame, m=None) -> pd.DataFrame:
    """Forecast the 24 hours after the last full day in the data."""
    m = m or fit_full(series)
    last = series["ts"].max()
    # forecast the day after the last COMPLETE day, using only data before it
    day = last.normalize() + pd.Timedelta(days=1) if last.hour == 23 else last.normalize()
    hist = series[series["ts"] < day]
    fut = future_frame(hist, day)
    if fut[FEATURES].isna().any().any():
        hist_end = hist["ts"].max()
        raise ValueError(f"Not enough history before {day.date()} (data ends {hist_end})")
    fut["forecast_mw"] = m.predict(fut[FEATURES])
    return fut[["ts", "forecast_mw"]]
