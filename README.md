# Ontario Electricity Demand: Databricks Pipeline, Forecast and AI Assistant

![ci](https://github.com/Snehachowdary56/ontario-demand-databricks/actions/workflows/ci.yml/badge.svg)

An end-to-end energy analytics project built in **Databricks** (Free Edition). It runs on public hourly demand data
from Ontario's grid operator (IESO) and has 4 parts:

- **Clean.** IESO's raw files are turned into one checked value per hour, and every fix is counted.
- **Forecast.** It predicts tomorrow's hourly demand and daily peak, and is tested against simple baselines.
- **Report.** A dashboard covers peaks, seasonality, when peaks happen, forecast accuracy and data quality.
- **Ask.** An AI assistant answers plain-English questions using only approved, read-only queries.

A daily scheduled job refreshes everything, and **monitoring** checks every run: a critical data quality problem fails the job and emails an alert before the dashboard is refreshed.

## Dashboard (Databricks)

![Forecast vs actual, last 14 days of the 2025 back-test](docs/img/dashboard_forecast_vs_actual.png)
![Monthly energy, Jan 2023 to Nov 2026](docs/img/dashboard_monthly.png)

Screenshots from the published Databricks dashboard. The assistant in `04_assistant` ran on the Databricks-hosted
**Llama 3.3 70B** endpoint, which chose the correct approved tool for the sample questions.

## Why peaks matter

Large Ontario electricity users pay part of their costs based on demand during the province's peak hours. Knowing
when the next peak is likely, and how reliable that forecast is, is the kind of question an energy services team
answers every day.

## Architecture

```
IESO CSVs ──► Volume (raw files)
              │  01_ingest_clean
              ▼
        bronze_demand_raw ──► silver_demand_hourly ──► data_quality_runs ──► data_quality_alerts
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
| Monitor | `src/demand/monitor.py` checks each run's quality report against thresholds: freshness (latest hour under 48 hours old), unfilled gaps, file format (unreadable rows), raw row volume vs the previous run (drop over 5%), missing hours and spikes. Every alert is logged to `data_quality_alerts`. Critical alerts fail the job, and the job emails `alert_email` on failure, so later steps never run on bad data. Warnings are logged only. |
| Report | 10 SQL queries (`sql/dashboard_queries.sql`) on views created by `03_reporting`. |
| Assistant | 6 read-only tools: daily peak, week peak, monthly summary, busiest days, forecast for a day, and data coverage. An LLM can choose the tool, but every number comes from the tool's result. Unknown tools or malformed LLM output fall back to a rule-based parser, and out-of-scope questions are refused. |

## Monitoring and alerts

| Rule | Severity | Fires when |
|---|---|---|
| freshness | critical | the latest clean hour is more than 48 hours old (IESO refresh failed) |
| unfilled_gaps | critical | a gap longer than 6 hours could not be filled |
| unparseable_rows | critical | rows have unreadable dates or hours (file format changed) |
| row_drop | critical | raw rows fell more than 5% compared with the previous run (a file is missing) |
| missing_hours | warning | more than 6 hours were inserted and filled in one run |
| spikes | warning | more than 5 isolated spikes were removed |

Deploy the job with an alert address: `databricks bundle deploy --var alert_email=you@example.com`.
Thresholds are in `DEFAULT_THRESHOLDS` and are covered by 4 unit tests.

## Results

Data: IESO hourly Ontario demand, 2023-01-01 to 2026-11-29 (**34,272 hourly readings**, 4 files).

**Data quality.** IESO's data is clean: there were 0 duplicates, 0 nulls and 0 out-of-range values. The pipeline
found **1 missing hour** (2025-05-01, hour ending 1), inserted it and filled it by interpolation, and the row is
marked `is_filled`.

My first spike rule compared each hour with a 2-week median, and it wrongly flagged **73 real heat-wave hours** as
errors, which are the peaks this project exists to study. I replaced it with a range check plus an isolated-jump
check (more than 3,000 MW away from both neighbouring hours; real ramps never exceed 2,066 MW/hour). A test now
makes sure a 3-day heat wave is never removed.

**Forecast, back-tested on all 8,760 hours of 2025** (trained on 2023-2024 only):

| Method | MAE (MW) | MAPE |
|---|---|---|
| **Gradient boosting (this project)** | **578** | **3.4%** |
| Same hour yesterday | 758 | 4.6% |
| Same hour last week | 1,197 | 7.0% |

- **24% lower error** than the best baseline.
- **Daily peak:** 3.8% average error on the peak MW; the peak hour was within 1 hour on **74.5%** of days (272 of 365).
- **Biggest single improvement:** adding the last value known at forecast time (yesterday 23:00) cut MAE from 703 to 578 MW.

Full numbers: [`results/local_run_2023_2026.json`](results/local_run_2023_2026.json). The same code runs in the
Databricks notebooks and writes these to `gold_forecast_metrics`.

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
tests/       10 tests on synthetic data, run in CI
databricks.yml  daily job as a Databricks Asset Bundle
```

## Limits

- **No weather data.** Temperature drives much of Ontario's demand, so adding a weather feed is the most valuable next step.
- **Gradient boosting is my choice, not a benchmark.** I chose gradient boosting for speed and did not compare it with other forecasting models.
- **The assistant answers only what its 6 tools cover.** That limit is deliberate.
