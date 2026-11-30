# Databricks notebook source
# MAGIC %md
# MAGIC # 01 Ingest and clean
# MAGIC Bronze: every raw row from the IESO files. Silver: one clean value per hour. Quality: what was fixed in this run.

# COMMAND ----------

import os, sys, glob, re, json
from datetime import datetime, timezone
sys.path.append(os.path.abspath("../src"))
from demand.ieso import read_reports
from demand.clean import clean

CATALOG, SCHEMA = "workspace", "energy"
RAW = f"/Volumes/{CATALOG}/{SCHEMA}/raw"
T = lambda name: f"{CATALOG}.{SCHEMA}.{name}"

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
spark.createDataFrame([quality]).write.mode("append").option("mergeSchema", "true").saveAsTable(T("data_quality_runs"))
print(json.dumps(quality, indent=2))
