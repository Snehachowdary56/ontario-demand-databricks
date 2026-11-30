# User guide: setting up and using the Ontario demand project in Databricks

For someone running this for the first time in Databricks Free Edition. About 45 minutes.

## 1. Bring the code into Databricks (5 min)

1. In Databricks, click **Workspace** in the left sidebar → **Home** → **Create** → **Git folder**.
2. Paste the repository URL `https://github.com/Snehachowdary56/ontario-demand-databricks` and click **Create Git folder**.
3. You now see `notebooks/`, `src/`, `sql/` and the other files. The notebooks import code from `src/`, so keep the folder structure.

## 2. Get the data (10 min)

1. Open `notebooks/00_setup` and click **Run all**. It creates the `workspace.energy` schema and the `raw` volume, and tries to download the files from IESO.
2. If it says *could not download*, download these from <https://reports-public.ieso.ca/public/Demand/>:
   `PUB_Demand_2023.csv`, `PUB_Demand_2024.csv`, `PUB_Demand_2025.csv`, `PUB_Demand_2026.csv`.
   Use the plain yearly names, not the `_v` versions.
3. Click **Catalog** → **workspace** → **energy** → **raw** → **Upload to this volume**, and drop in the 4 files.

## 3. Run the pipeline (10 min)

Open each notebook and click **Run all**, in order:

| Notebook | What it does | Look for |
|---|---|---|
| `01_ingest_clean` | Reads the files, builds one clean value per hour | A printed quality report: duplicates, missing hours, spikes, values filled |
| `02_forecast` | Tests the forecast on the last full year, then forecasts the next day | Model error (MAE, MAPE) vs the two baselines |
| `03_reporting` | Creates the views the dashboard uses | A table of the last 12 months |
| `04_assistant` | Answers sample questions | 7 questions with answers; the last one should be politely refused |

## 4. Build the dashboard (15 min)

1. **Dashboards** → **Create dashboard**. Name it *Ontario electricity demand*.
2. Open the **Data** tab → **Create from SQL**, and paste each query from `sql/dashboard_queries.sql` (9 queries).
3. Go back to the canvas and add a visualization for each:

| Query | Visualization |
|---|---|
| 1 KPI | Counter (latest peak MW) |
| 2 Daily peak | Line: x = day, y = peak_mw and avg_mw |
| 3 Monthly | Bar: x = month, y = energy_gwh |
| 4 Peak hours | Bar: x = peak_hour_ending, y = days |
| 5 Hour × weekday | Heatmap: x = hour_ending, y = weekday, color = avg_mw |
| 6 Forecast vs actual | Line: x = ts, y = actual_mw and forecast_mw |
| 7 Accuracy | Table |
| 8 Next-day forecast | Line: x = ts, y = forecast_mw |
| 9 Data quality | Table |

4. Click **Publish**. Take a screenshot for the README (save it as `docs/dashboard.png`).

## 5. Automate it (5 min)

1. **Jobs & Pipelines** → **Create job**. Name: *Ontario demand daily refresh*.
2. Add 3 notebook tasks in order: `01_ingest_clean` → `02_forecast` (depends on the first) → `03_reporting` (depends on the second).
3. **Add trigger** → **Scheduled** → every day at 07:30, time zone America/Toronto. Click **Run now** once to test it.

(Or, with the Databricks CLI: `databricks bundle deploy`; the job is defined in `databricks.yml`.)

To keep it current, upload a fresh `PUB_Demand_2026.csv` from IESO; the job picks it up on the next run.

## 6. Ask the assistant

Open `04_assistant`, type a question in the **question** box at the top, and run the last cell. It can answer:

- the peak on a day: *What was the peak on 2025-07-15?*
- the peak in a week: *Week starting 2025-01-20 peak?*
- a month: *Monthly summary for August 2025*
- the busiest days: *Top 5 busiest days in 2025*
- the forecast: *What is tomorrow's forecast?*
- the data range: *How much data do we have?*

Anything else gets a clear "I can only answer…" message instead of a guess.

## Troubleshooting

| Problem | Fix |
|---|---|
| `No PUB_Demand_YYYY.csv files` | Upload the files to `workspace.energy.raw` (step 2) |
| `ModuleNotFoundError: demand` | Open the notebook from inside the Git folder, not a copy |
| Compute stopped for the day | Free Edition has a daily quota; try again tomorrow. Your tables are kept. |
| Assistant says "LLM endpoint not available" | Fine: it uses the rule-based parser. To use an LLM, set `ENDPOINT` to a chat model listed under **Serving**. |
