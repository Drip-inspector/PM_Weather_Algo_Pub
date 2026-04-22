import sqlite3
conn = sqlite3.connect('backtest/backtest_results.db')
cur = conn.cursor()

# ICON accuracy by city
cur.execute('''
    SELECT 
        f.city,
        COUNT(DISTINCT f.target_date) as days,
        AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(DISTINCT f.target_date) as within_2f
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.source = 'icon_seamless'
    GROUP BY f.city
    ORDER BY mae
''')
print('ICON by city:')
print('City           Days     MAE        Within 2F')
print('-' * 50)
for row in cur.fetchall():
    print(f'{row[0]:<15}{row[1]:<9}{row[2]:.2f}F      {row[3]:.1f}%')

# GFS_SEAMLESS by city (better than HRRR)
print()
cur.execute('''
    SELECT 
        f.city,
        AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(DISTINCT f.target_date) as within_2f
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    WHERE f.source = 'gfs_seamless'
    GROUP BY f.city
    ORDER BY mae
''')
print('GFS Seamless by city:')
print('City           MAE        Within 2F')
print('-' * 40)
for row in cur.fetchall():
    print(f'{row[0]:<15}{row[1]:.2f}F      {row[2]:.1f}%')
