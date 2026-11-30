# Databricks notebook source
# MAGIC %md
# MAGIC # 04 Demand assistant
# MAGIC Answers plain-English questions using only 6 approved, read-only tools over the tables.
# MAGIC If a Databricks-hosted LLM endpoint is available it picks the tool; otherwise a rule-based parser does.
# MAGIC Either way, every number in an answer comes from the data, not from the LLM.

# COMMAND ----------

import os, sys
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
from demand.assistant import DemandAssistant

S = "workspace.energy"
hourly = spark.table(f"{S}.silver_demand_hourly").toPandas()
forecast = spark.table(f"{S}.gold_demand_forecast").toPandas()

ENDPOINT = "databricks-meta-llama-3-3-70b-instruct"  # change to any chat endpoint listed under Serving
def llm(prompt: str) -> str:
    from mlflow.deployments import get_deploy_client
    r = get_deploy_client("databricks").predict(endpoint=ENDPOINT, inputs={"messages": [{"role": "user", "content": prompt}], "max_tokens": 200})
    return r["choices"][0]["message"]["content"]

try:
    llm('Reply with {"ok": true}')
    assistant = DemandAssistant(hourly, forecast, llm=llm)
    print("Using LLM endpoint", ENDPOINT)
except Exception as e:
    assistant = DemandAssistant(hourly, forecast)
    print(f"LLM endpoint not available ({type(e).__name__}); using the rule-based parser")

# COMMAND ----------

questions = ["How much data do we have?", "What was the peak on 2025-07-15?", "Week starting 2025-01-20 peak?",
             "Monthly summary for August 2025", "Top 5 busiest days in 2025", "What is tomorrow's forecast?",
             "What will electricity prices be next year?"]
display(pd.DataFrame([{"question": q, "tool": (a := assistant.ask(q)).tool, "answer": a.text} for q in questions]))

# COMMAND ----------

dbutils.widgets.text("question", "What was the peak on 2025-07-15?")
print(assistant.ask(dbutils.widgets.get("question")).text)
