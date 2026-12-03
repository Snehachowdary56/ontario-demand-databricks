-- Ontario demand dashboard: one query per panel. Paste each into Dashboards -> Data -> Create from SQL.

-- 1. KPI: latest data hour and yesterday's peak
SELECT MAX(day) AS latest_day, MAX_BY(peak_mw, day) AS latest_peak_mw, MAX_BY(peak_hour_ending, day) AS latest_peak_hour_ending
FROM workspace.energy.gold_daily_summary;

-- 2. Daily peak demand over time (line)
SELECT day, peak_mw, avg_mw FROM workspace.energy.gold_daily_summary ORDER BY day;

-- 3. Monthly energy and peak (bar)
SELECT month, energy_gwh, peak_mw FROM workspace.energy.gold_monthly_summary ORDER BY month;

-- 4. When do daily peaks happen? (bar: hour ending vs number of days)
SELECT peak_hour_ending, days FROM workspace.energy.gold_peak_hours ORDER BY peak_hour_ending;

-- 5. Average demand by hour and weekday (heatmap)
SELECT DAYOFWEEK(ts) AS weekday, HOUR(ts) + 1 AS hour_ending, AVG(ontario_mw) AS avg_mw
FROM workspace.energy.silver_demand_hourly GROUP BY ALL;

-- 6. Forecast vs actual, last 14 days of the back-test (line)
SELECT ts, ontario_mw AS actual_mw, forecast_mw FROM workspace.energy.gold_forecast_backtest
WHERE ts >= (SELECT MAX(ts) - INTERVAL 14 DAYS FROM workspace.energy.gold_forecast_backtest) ORDER BY ts;

-- 7. Forecast accuracy vs baselines (table, latest run)
SELECT model_mae_mw, baseline_yesterday_mae_mw, baseline_last_week_mae_mw, mae_improvement_vs_best_baseline_pct,
       model_mape_pct, peak_mape_pct, peak_hour_within_1h_pct
FROM workspace.energy.gold_forecast_metrics ORDER BY run_at DESC LIMIT 1;

-- 8. Next-day forecast (line)
SELECT ts, forecast_mw FROM workspace.energy.gold_demand_forecast ORDER BY ts;

-- 9. Data quality: fixes per run (table)
SELECT run_at, raw_rows, clean_rows, duplicate_hours, missing_hours_inserted, spikes_removed, values_filled
FROM workspace.energy.data_quality_runs ORDER BY run_at DESC;

-- 10. Monitoring: data quality alerts per run (table; critical alerts fail the daily job)
SELECT run_at, severity, rule, value, threshold, message
FROM workspace.energy.data_quality_alerts ORDER BY run_at DESC;
