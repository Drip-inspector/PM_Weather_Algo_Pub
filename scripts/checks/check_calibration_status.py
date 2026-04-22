"""Check calibration backtest status."""
import sqlite3
import yaml

# Check calibration database
conn = sqlite3.connect('data/calibration.db')
cursor = conn.cursor()

# Get total records
cursor.execute('SELECT COUNT(*) FROM calibration_data')
total = cursor.fetchone()[0]

# Get records by city
cursor.execute('SELECT city, COUNT(*) as cnt FROM calibration_data GROUP BY city ORDER BY cnt DESC')
by_city = cursor.fetchall()

# Get date range
cursor.execute('SELECT MIN(target_date), MAX(target_date) FROM calibration_data')
date_range = cursor.fetchone()

# Get sample of forecast errors
cursor.execute('''
    SELECT city, AVG(ABS(forecast_high_c - actual_high_c)) as mae,
           COUNT(*) as n
    FROM calibration_data 
    WHERE actual_high_c IS NOT NULL
    GROUP BY city
''')
errors = cursor.fetchall()

conn.close()

# Check seasonal calibration file
with open('config/calibration_seasonal.yaml', 'r') as f:
    seasonal = yaml.safe_load(f)

print('=== CALIBRATION BACKTEST STATUS ===')
print(f'Total records: {total:,}')
print(f'Date range: {date_range[0]} to {date_range[1]}')
print()
print('Records by city:')
for city, cnt in by_city:
    print(f'  {city}: {cnt:,}')
print()
print('Mean Absolute Error by city:')
for city, mae, n in errors:
    if mae:
        print(f'  {city}: {mae:.2f}C (n={n})')
print()
print('Seasonal calibration (sigma by season):')
for city, seasons in seasonal.items():
    w = seasons.get('winter', 'N/A')
    sp = seasons.get('spring', 'N/A')
    su = seasons.get('summer', 'N/A')
    f = seasons.get('fall', 'N/A')
    print(f'  {city}: W={w}C Sp={sp}C Su={su}C F={f}C')
