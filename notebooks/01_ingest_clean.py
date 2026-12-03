# Databricks notebook source
# MAGIC %md
# MAGIC # 01 Ingest and clean
# MAGIC Bronze: every raw row from the IESO files. Silver: one clean value per hour. Quality: what was fixed in this run.

# COMMAND ----------

import os, sys, glob, re, json
from datetime import datetime, timezone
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
from demand.ieso import read_reports
from demand.clean import clean
from demand.monitor import check_run, to_rows, raise_if_critical

CATALOG, SCHEMA = "workspace", "energy"
RAW = f"/Volumes/{CATALOG}/{SCHEMA}/raw"
T = lambda name: f"{CATALOG}.{SCHEMA}.{name}"

# COMMAND ----------

# Refresh the current year's file from IESO so the daily job always has the latest hours (older years don't change)
import urllib.request
year = datetime.now(timezone.utc).year
try:
    urllib.request.urlretrieve(f"https://reports-public.ieso.ca/public/Demand/PUB_Demand_{year}.csv", f"{RAW}/PUB_Demand_{year}.csv")
    print(f"refreshed PUB_Demand_{year}.csv from IESO")
except Exception as e:
    print(f"could not refresh from IESO ({type(e).__name__}); using the files already in the volume")

# COMMAND ----------

files = sorted(p for p in glob.glob(f"{RAW}/PUB_Demand_*.csv") if re.search(r"PUB_Demand_\d{4}\.csv$", p))
assert files, f"No PUB_Demand_YYYY.csv files in {RAW}. Run 00_setup and upload them."
raw = read_reports(files)
spark.createDataFrame(raw.astype({"date": str})).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(T("bronze_demand_raw"))
print(f"{len(files)} files, {len(raw):,} raw rows")

# COMMAND ----------

hourly, quality = clean(raw)
spark.createDataFrame(hourly).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(T("silver_demand_hourly"))
quality.update(run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), files=len(files))
# previous run (if any) for the row-volume check
previous = None
if spark.catalog.tableExists(T("data_quality_runs")):
    last = spark.table(T("data_quality_runs")).orderBy("run_at", ascending=False).limit(1).collect()
    previous = last[0].asDict() if last else None
spark.createDataFrame([quality]).write.mode("append").option("mergeSchema", "true").saveAsTable(T("data_quality_runs"))
print(json.dumps(quality, indent=2))

# COMMAND ----------

# MAGIC %md
# MAGIC Monitoring: check this run against thresholds (freshness, completeness, spikes, file format, row volume).
# MAGIC Every alert is logged to `data_quality_alerts`. A critical alert fails the job, so Databricks emails the
# MAGIC job's alert address and the forecast and dashboard are not refreshed from bad data.

# COMMAND ----------

alerts = check_run(quality, previous)
rows = to_rows(alerts, quality["run_at"])
if rows:
    spark.createDataFrame(rows).write.mode("append").option("mergeSchema", "true").saveAsTable(T("data_quality_alerts"))
print(f"{len(alerts)} alert(s):", *[f"- [{a.severity}] {a.rule}: {a.message}" for a in alerts], sep="\n")
raise_if_critical(alerts)
