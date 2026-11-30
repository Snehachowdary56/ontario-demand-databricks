# Databricks notebook source
# MAGIC %md
# MAGIC # 00 Setup
# MAGIC Creates the schema and a volume for the raw IESO files. Run once.
# MAGIC
# MAGIC Then upload `PUB_Demand_2023.csv`, `PUB_Demand_2024.csv`, `PUB_Demand_2025.csv` and `PUB_Demand_2026.csv`
# MAGIC (from reports-public.ieso.ca/public/Demand/) to the volume path printed below:
# MAGIC **Catalog → workspace → energy → raw → Upload to this volume**.

# COMMAND ----------

CATALOG, SCHEMA, VOLUME = "workspace", "energy", "raw"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")
RAW = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"
print("Upload the IESO CSV files to:", RAW)

# COMMAND ----------

# MAGIC %md
# MAGIC Optional: try downloading straight from IESO. Free Edition limits outbound internet, so this may be blocked;
# MAGIC if it is, upload the files by hand as described above.

# COMMAND ----------

import urllib.request
for year in [2023, 2024, 2025, 2026]:
    name = f"PUB_Demand_{year}.csv"
    try:
        urllib.request.urlretrieve(f"https://reports-public.ieso.ca/public/Demand/{name}", f"{RAW}/{name}")
        print("downloaded", name)
    except Exception as e:
        print(f"could not download {name} ({type(e).__name__}); upload it by hand")
