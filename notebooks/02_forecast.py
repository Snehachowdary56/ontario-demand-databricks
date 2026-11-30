# Databricks notebook source
# MAGIC %md
# MAGIC # 02 Forecast
# MAGIC Back-tests a day-ahead model on the last full year it has not seen, against two simple baselines,
# MAGIC then forecasts the next day. Results go to tables for the dashboard and the assistant.

# COMMAND ----------

import os, sys, json
from datetime import datetime, timezone
import pandas as pd
# Databricks' workspace file system sometimes fails a read with "[Errno 5] Input/output error". Copy the code to
# local disk with retries, then import it from there.
import os, sys, shutil, time
def _load_src(src=os.path.abspath("../src"), dst="/tmp/ontario_src"):
    for attempt in range(6):
        try:
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
            break
        except OSError:
            if attempt == 5:
                raise
            time.sleep(2 * (attempt + 1))
    for name in [m for m in sys.modules if m == "demand" or m.startswith("demand.")]:
        del sys.modules[name]
    sys.path.insert(0, dst)
_load_src()
from demand.forecast import backtest, fit_full, forecast_next_day

CATALOG, SCHEMA = "workspace", "energy"
T = lambda name: f"{CATALOG}.{SCHEMA}.{name}"
hourly = spark.table(T("silver_demand_hourly")).toPandas()
hourly["ts"] = pd.to_datetime(hourly["ts"])

# COMMAND ----------

last_full_year = hourly["ts"].dt.year.max() - (0 if hourly["ts"].max().month == 12 and hourly["ts"].max().day == 31 else 1)
test_start = f"{last_full_year}-01-01"
bt, scores = backtest(hourly[hourly["ts"] < f"{last_full_year + 1}-01-01"], test_start)
print(json.dumps(scores, indent=2))

# COMMAND ----------

run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
spark.createDataFrame(bt).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(T("gold_forecast_backtest"))
flat = {"run_at": run_at, "test_start": scores["test_start"], "test_end": scores["test_end"], "test_hours": scores["test_hours"],
        "model_mae_mw": scores["model"]["mae_mw"], "model_mape_pct": scores["model"]["mape_pct"],
        "baseline_yesterday_mae_mw": scores["baseline_yesterday"]["mae_mw"],
        "baseline_last_week_mae_mw": scores["baseline_last_week"]["mae_mw"],
        "mae_improvement_vs_best_baseline_pct": scores["mae_improvement_vs_best_baseline_pct"],
        "peak_mape_pct": scores["daily_peak"]["peak_mape_pct"],
        "peak_hour_within_1h_pct": scores["daily_peak"]["peak_hour_within_1h_pct"]}
spark.createDataFrame([flat]).write.mode("append").option("mergeSchema", "true").saveAsTable(T("gold_forecast_metrics"))

# COMMAND ----------

fc = forecast_next_day(hourly, fit_full(hourly)).assign(created_at=run_at)
spark.createDataFrame(fc).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(T("gold_demand_forecast"))
display(fc)
