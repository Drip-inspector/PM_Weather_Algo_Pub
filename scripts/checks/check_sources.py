import sqlite3

# Check the main forecast_errors table
conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
cursor = conn.cursor()

# Get columns
cursor.execute('PRAGMA table_info(forecast_errors)')
columns = [r[1] for r in cursor.fetchall()]
print(f'forecast_errors columns: {columns}')

# Check if there's a source column
if 'source' in columns:
    cursor.execute('SELECT source, COUNT(*) as cnt FROM forecast_errors GROUP BY source ORDER BY cnt DESC')
    print('\nSources in forecast_errors:')
    for source, count in cursor.fetchall():
        print(f'  {source}: {count} records')
else:
    # Maybe it's forecast_source or something similar
    cursor.execute('SELECT * FROM forecast_errors LIMIT 3')
    rows = cursor.fetchall()
    print('\nSample rows:')
    for row in rows:
        print(f'  {dict(zip(columns, row))}')

conn.close()

# Also check backtest\backtest_results.db
print('\n=== backtest/backtest_results.db ===')
conn = sqlite3.connect('backtest/backtest_results.db')
cursor = conn.cursor()

cursor.execute('SELECT source, COUNT(*) as cnt FROM forecasts GROUP BY source ORDER BY cnt DESC')
print('Sources in forecasts:')
for source, count in cursor.fetchall():
    print(f'  {source}: {count} records')

conn.close()
