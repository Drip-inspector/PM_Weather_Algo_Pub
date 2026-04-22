import sqlite3

conn = sqlite3.connect('backtest/backtest_results.db')
cursor = conn.cursor()

# Check ECMWF forecasts vs actuals - with correct column names
print('=== ECMWF Sample Data ===')
cursor.execute('''
    SELECT f.city, f.target_date, f.forecast_high_f, a.actual_high_f, 
           ABS(f.forecast_high_f - a.actual_high_f) as error_f
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.source = 'ecmwf_ifs'
    LIMIT 20
''')
for row in cursor.fetchall():
    city, date, forecast, actual, error = row
    print(f'  {city} {date}: forecast={forecast:.1f}F, actual={actual:.1f}F, error={error:.1f}F')

print()
print('=== ECMWF Stats ===')
cursor.execute('''
    SELECT AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae_f,
           COUNT(*) as n
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.source = 'ecmwf_ifs'
''')
mae, n = cursor.fetchone()
print(f'MAE: {mae:.2f}°F ({mae/1.8:.2f}°C) over {n} samples')

# Compare with GFS
print()
print('=== GFS Seamless Stats ===')
cursor.execute('''
    SELECT AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae_f,
           COUNT(*) as n
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.source = 'gfs_seamless'
''')
mae, n = cursor.fetchone()
print(f'MAE: {mae:.2f}°F ({mae/1.8:.2f}°C) over {n} samples')

# Check why metrics table shows 0.0 for ECMWF
print()
print('=== Checking metrics table ===')
cursor.execute("SELECT * FROM metrics WHERE source = 'ecmwf_ifs' LIMIT 3")
for row in cursor.fetchall():
    print(row)

conn.close()
