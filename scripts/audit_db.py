import sqlite3
import statistics

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
cursor = conn.cursor()

# Total count
cursor.execute('SELECT COUNT(*) FROM forecast_errors')
total = cursor.fetchone()[0]
print(f'Total records: {total}')
print(f'Expected: 14,235 (13 cities × 365 days × 3 lead times)')
print(f'Progress: {total/14235*100:.1f}%')
print()

# Count by lead_days
print('=== BY LEAD DAYS ===')
cursor.execute('SELECT lead_days, COUNT(*) FROM forecast_errors GROUP BY lead_days ORDER BY lead_days')
for row in cursor.fetchall():
    expected = 13 * 365  # 4745 per lead day
    print(f'  Lead {row[0]}d: {row[1]} records ({row[1]/expected*100:.1f}% of expected {expected})')
print()

# Count by city
print('=== BY CITY ===')
cursor.execute('SELECT city, COUNT(*) FROM forecast_errors GROUP BY city ORDER BY city')
city_counts = cursor.fetchall()
for row in city_counts:
    expected = 365 * 3  # 1095 per city
    print(f'  {row[0]}: {row[1]} records ({row[1]/expected*100:.1f}% of expected {expected})')
print()

# Check which cities are present
print('=== CITIES PRESENT ===')
cursor.execute('SELECT DISTINCT city FROM forecast_errors ORDER BY city')
cities = [r[0] for r in cursor.fetchall()]
print(f'Cities ({len(cities)}): {cities}')
print()

# MAE by city and lead_days
print('=== MAE BY CITY AND LEAD DAYS (in °C) ===')
cursor.execute('''
    SELECT city, lead_days, 
           AVG(ABS(error_c)) as mae,
           COUNT(*) as n
    FROM forecast_errors 
    GROUP BY city, lead_days 
    ORDER BY city, lead_days
''')
results = cursor.fetchall()
current_city = None
for city, lead_days, mae, n in results:
    if city != current_city:
        print(f'\n{city}:')
        current_city = city
    flag = ' ⚠️ HIGH' if mae > 3.0 else ''
    print(f'  {lead_days}d: MAE={mae:.2f}°C (n={n}){flag}')
print()

# Check for outlier MAE values > 4°C
print('=== SUSPICIOUS MAE VALUES (>4°C) ===')
cursor.execute('''
    SELECT city, lead_days, 
           AVG(ABS(error_c)) as mae,
           MAX(ABS(error_c)) as max_err,
           COUNT(*) as n
    FROM forecast_errors 
    GROUP BY city, lead_days 
    HAVING AVG(ABS(error_c)) > 4.0
    ORDER BY mae DESC
''')
suspicious = cursor.fetchall()
if suspicious:
    for city, lead_days, mae, max_err, n in suspicious:
        print(f'  {city} {lead_days}d: MAE={mae:.2f}°C, max_err={max_err:.2f}°C (n={n})')
else:
    print('  None found')
print()

# Check for extreme individual errors
print('=== EXTREME INDIVIDUAL ERRORS (>10°C) ===')
cursor.execute('''
    SELECT city, target_date, lead_days, forecast_temp_c, actual_temp_c, error_c
    FROM forecast_errors 
    WHERE ABS(error_c) > 10
    ORDER BY ABS(error_c) DESC
    LIMIT 20
''')
extremes = cursor.fetchall()
if extremes:
    for city, date, lead, forecast, actual, err in extremes:
        print(f'  {city} {date} {lead}d: forecast={forecast}°C actual={actual}°C error={err:.1f}°C')
else:
    print('  None found')

conn.close()
