import sqlite3

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
cursor = conn.cursor()

# Check forecast_errors for any suspiciously perfect data
print('=== Sample forecast_errors ===')
cursor.execute('''
    SELECT city, target_date, lead_days, forecast_temp_c, actual_temp_c, error_c
    FROM forecast_errors
    ORDER BY RANDOM()
    LIMIT 20
''')
for row in cursor.fetchall():
    city, date, lead, forecast, actual, error = row
    print(f'  {city} {date} lead={lead}d: forecast={forecast:.1f}C, actual={actual:.1f}C, error={error:.1f}C')

# Check for perfect predictions (suspicious)
print()
cursor.execute('SELECT COUNT(*) FROM forecast_errors WHERE ABS(error_c) < 0.01')
perfect = cursor.fetchone()[0]
cursor.execute('SELECT COUNT(*) FROM forecast_errors')
total = cursor.fetchone()[0]
print(f'Perfect predictions (error < 0.01C): {perfect}/{total} ({100*perfect/total:.1f}%)')

# Check error distribution
print()
print('=== Error Distribution ===')
cursor.execute('SELECT AVG(ABS(error_c)), MIN(error_c), MAX(error_c) FROM forecast_errors')
avg_mae, min_e, max_e = cursor.fetchone()
print(f'  MAE: {avg_mae:.2f}°C')
print(f'  Range: {min_e:.2f} to {max_e:.2f}°C')

# By city
print()
print('=== MAE by City ===')
cursor.execute('''
    SELECT city, COUNT(*) as n, AVG(ABS(error_c)) as mae
    FROM forecast_errors
    GROUP BY city
    ORDER BY mae
''')
for row in cursor.fetchall():
    city, n, mae = row
    print(f'  {city}: {mae:.2f}°C ({n} samples)')

conn.close()
