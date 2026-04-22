import sqlite3
conn = sqlite3.connect('backtest/backtest_results.db')
cur = conn.cursor()

# Deduplicate by getting one forecast per city/date/source
# Then compute accuracy

print("="*60)
print("ICON SEAMLESS - BY CITY")
print("="*60)
cur.execute('''
    WITH unique_forecasts AS (
        SELECT DISTINCT f.city, f.target_date, f.forecast_high_f
        FROM forecasts f
        WHERE f.source = 'icon_seamless'
    )
    SELECT 
        uf.city,
        COUNT(*) as days,
        AVG(ABS(uf.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(uf.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
    FROM unique_forecasts uf
    JOIN actuals a ON uf.city = a.city AND uf.target_date = a.date
    GROUP BY uf.city
    ORDER BY mae
''')
print(f"{'City':<14} {'Days':<6} {'MAE':<10} {'Within 2F':<10}")
print("-"*40)
for row in cur.fetchall():
    print(f"{row[0]:<14} {row[1]:<6} {row[2]:.2f}F      {row[3]:.1f}%")

print()
print("="*60)
print("GFS SEAMLESS - BY CITY")
print("="*60)
cur.execute('''
    WITH unique_forecasts AS (
        SELECT DISTINCT f.city, f.target_date, f.forecast_high_f
        FROM forecasts f
        WHERE f.source = 'gfs_seamless'
    )
    SELECT 
        uf.city,
        COUNT(*) as days,
        AVG(ABS(uf.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(uf.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
    FROM unique_forecasts uf
    JOIN actuals a ON uf.city = a.city AND uf.target_date = a.date
    GROUP BY uf.city
    ORDER BY mae
''')
print(f"{'City':<14} {'Days':<6} {'MAE':<10} {'Within 2F':<10}")
print("-"*40)
for row in cur.fetchall():
    print(f"{row[0]:<14} {row[1]:<6} {row[2]:.2f}F      {row[3]:.1f}%")

print()
print("="*60)
print("GFS+HRRR - BY CITY (US only)")  
print("="*60)
cur.execute('''
    WITH unique_forecasts AS (
        SELECT DISTINCT f.city, f.target_date, f.forecast_high_f
        FROM forecasts f
        WHERE f.source = 'gfs_hrrr'
    )
    SELECT 
        uf.city,
        COUNT(*) as days,
        AVG(ABS(uf.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(uf.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
    FROM unique_forecasts uf
    JOIN actuals a ON uf.city = a.city AND uf.target_date = a.date
    GROUP BY uf.city
    ORDER BY mae
''')
print(f"{'City':<14} {'Days':<6} {'MAE':<10} {'Within 2F':<10}")
print("-"*40)
for row in cur.fetchall():
    print(f"{row[0]:<14} {row[1]:<6} {row[2]:.2f}F      {row[3]:.1f}%")

# Overall comparison
print()
print("="*60)
print("OVERALL MODEL COMPARISON")
print("="*60)
cur.execute('''
    WITH unique_forecasts AS (
        SELECT DISTINCT f.source, f.city, f.target_date, f.forecast_high_f
        FROM forecasts f
        WHERE f.source != 'ecmwf_ifs'
    )
    SELECT 
        uf.source,
        COUNT(*) as n,
        AVG(ABS(uf.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(uf.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f,
        SUM(CASE WHEN ABS(uf.forecast_high_f - a.actual_high_f) <= 3 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_3f
    FROM unique_forecasts uf
    JOIN actuals a ON uf.city = a.city AND uf.target_date = a.date
    GROUP BY uf.source
    ORDER BY mae
''')
print(f"{'Model':<18} {'N':<6} {'MAE':<10} {'Within 2F':<12} {'Within 3F':<10}")
print("-"*56)
for row in cur.fetchall():
    print(f"{row[0]:<18} {row[1]:<6} {row[2]:.2f}F      {row[3]:.1f}%        {row[4]:.1f}%")
