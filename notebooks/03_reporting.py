# Databricks notebook source
# MAGIC %md
# MAGIC # 03 Reporting views
# MAGIC Views the dashboard reads from. The dashboard queries themselves are in `sql/dashboard_queries.sql`.

# COMMAND ----------

S = "workspace.energy"
spark.sql(f"""CREATE OR REPLACE VIEW {S}.gold_daily_summary AS
SELECT CAST(ts AS DATE) AS day,
       MAX(ontario_mw) AS peak_mw,
       MAX_BY(HOUR(ts) + 1, ontario_mw) AS peak_hour_ending,
       AVG(ontario_mw) AS avg_mw,
       MIN(ontario_mw) AS min_mw,
       SUM(ontario_mw) / 1000 AS energy_gwh,
       SUM(CAST(is_filled AS INT)) AS filled_hours
FROM {S}.silver_demand_hourly GROUP BY CAST(ts AS DATE)""")
spark.sql(f"""CREATE OR REPLACE VIEW {S}.gold_monthly_summary AS
SELECT DATE_TRUNC('MONTH', day) AS month, MAX(peak_mw) AS peak_mw, AVG(avg_mw) AS avg_mw, SUM(energy_gwh) AS energy_gwh
FROM {S}.gold_daily_summary GROUP BY DATE_TRUNC('MONTH', day)""")
spark.sql(f"""CREATE OR REPLACE VIEW {S}.gold_peak_hours AS
SELECT peak_hour_ending, COUNT(*) AS days FROM {S}.gold_daily_summary GROUP BY peak_hour_ending""")
display(spark.sql(f"SELECT * FROM {S}.gold_monthly_summary ORDER BY month DESC LIMIT 12"))
