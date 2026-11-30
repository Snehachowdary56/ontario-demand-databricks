# Ontario Electricity Demand: Databricks Pipeline, Forecast and AI Assistant

![ci](https://github.com/Snehachowdary56/ontario-demand-databricks/actions/workflows/ci.yml/badge.svg)

An end-to-end energy analytics project built in **Databricks** (Free Edition). It runs on public hourly demand data
from Ontario's grid operator (IESO) and has 4 parts:

- **Clean.** IESO's raw files are turned into one checked value per hour, and every fix is counted.
- **Forecast.** It predicts tomorrow's hourly demand and daily peak, and is tested against simple baselines.
- **Report.** A dashboard covers peaks, seasonality, when peaks happen, forecast accuracy and data quality.
- **Ask.** An AI assistant answers plain-English questions using only approved, read-only queries.

A daily scheduled job refreshes everything.

## Why peaks matter

Large Ontario electricity users pay part of their costs based on demand during the province's peak hours. Knowing
when the next peak is likely, and how reliable that forecast is, is the kind of question an energy services team
answers every day.

## Architecture

```
IESO CSVs ──► Volume (raw files)
              │  01_ingest_clean
              ▼
        bronze_demand_raw ──► silver_demand_hourly ──► data_quality_runs
                                   │  02_forecast
                                   ▼
               gold_forecast_backtest, gold_forecast_metrics, gold_demand_forecast
                                   │  03_reporting
                                   ▼
            gold_daily_summary, gold_monthly_summary, gold_peak_hours ──► Dashboard (9 panels)
                                   │
                                   └──► 04_assistant (6 approved tools, optional LLM)
            Job: 01 → 02 → 03, daily 07:30 America/Toronto
```

## What each step does

| Step | Details |
|---|---|
| Clean | Converts IESO's hour-ending EST times to timestamps, drops duplicate hours, flags non-positive values and spikes (more than 6 robust standard deviations from the same hour's 2-week median), inserts missing hours and fills gaps of up to 6 hours. Every filled value is marked `is_filled`. |
| Forecast | Gradient-boosted trees on calendar features, Ontario holidays (computed in code) and lags of at least 24 hours, so a forecast made at midnight uses only data available then. It is tested on the last full year it never saw, against "same hour yesterday" and "same hour last week". |
| Report | 9 SQL queries (`sql/dashboard_queries.sql`) on views created by `03_reporting`. |
| Assistant | 6 read-only tools: daily peak, week peak, monthly summary, busiest days, forecast for a day, and data coverage. An LLM can choose the tool, but every number comes from the tool's result. Unknown tools or malformed LLM output fall back to a rule-based parser, and out-of-scope questions are refused. |

## Results

Results from the first run on the real IESO data are added here.

## Run it

See **[docs/user_guide.md](docs/user_guide.md)** for step-by-step setup in Databricks Free Edition: Git folder,
upload, running the notebooks, building the dashboard and scheduling the job.

Tests run locally on synthetic data in the IESO format (real files are not committed):

```bash
pip install -r requirements.txt
python -m pytest -q
```

## Layout

```
notebooks/   00_setup, 01_ingest_clean, 02_forecast, 03_reporting, 04_assistant (Databricks source format)
src/demand/  ieso.py (parse), clean.py, features.py (holidays, lags), forecast.py (back-test), assistant.py
sql/         dashboard queries
tests/       9 tests on synthetic data, run in CI
databricks.yml  daily job as a Databricks Asset Bundle
```

## Limits

- **No weather data.** Temperature drives much of Ontario's demand, so adding a weather feed is the most valuable next step.
- **Gradient boosting is my choice, not a benchmark.** I chose gradient boosting for speed and did not compare it with other forecasting models.
- **The assistant answers only what its 6 tools cover.** That limit is deliberate.
