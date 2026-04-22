"""Check Seoul forecast accuracy from backtest DB."""

import sqlite3
conn = sqlite3.connect('backtest/backtest_results.db')
cur = conn.cursor()

# Get Seoul metrics
cur.execute("SELECT source, lead_bucket, mae, n_samples FROM metrics WHERE city = 'seoul' ORDER BY mae")
print('Seoul MAE by source/lead:')
for row in cur.fetchall():
    source, lead, mae, n = row
    mae_c = mae * 5/9
    print(f'  {source:<20} {lead:<10} MAE: {mae:.2f}°F ({mae_c:.2f}°C) n={n}')

# Get recent Seoul forecasts vs actuals
print()
print('Seoul Recent Errors:')
cur.execute("""
    SELECT f.target_date, f.source, f.forecast_high_f, a.actual_high_f,
           ABS(f.forecast_high_f - a.actual_high_f) as error_f
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.city = 'seoul'
    ORDER BY f.target_date DESC
    LIMIT 15
""")
print('Date       | Source          | Forecast | Actual | Error')
print('-' * 60)
for row in cur.fetchall():
    date, source, fcst, actual, err = row
    fcst_c = (fcst - 32) * 5/9
    actual_c = (actual - 32) * 5/9
    err_c = err * 5/9
    print(f'{date} | {source:<15} | {fcst_c:>5.1f}°C  | {actual_c:>5.1f}°C | {err_c:.1f}°C')

# Overall stats
cur.execute("""
    SELECT AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
           COUNT(*) as n
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.city = 'seoul' AND f.source = 'gfs_seamless'
""")
mae, n = cur.fetchone()
if mae:
    print(f'\nGFS Seamless Overall MAE: {mae:.2f}°F ({mae*5/9:.2f}°C) n={n}')

conn.close()
