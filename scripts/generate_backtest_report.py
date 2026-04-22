import sqlite3
import os

db_path = 'backtest/backtest_results.db'
conn = sqlite3.connect(db_path)
cur = conn.cursor()

print("=" * 60)
print("MODEL ACCURACY BACKTEST REPORT")
print("=" * 60)
print()

# Get date range
cur.execute("SELECT MIN(target_date), MAX(target_date) FROM forecasts")
dates = cur.fetchone()
print(f"Test Period: {dates[0]} to {dates[1]}")

# Count forecasts
cur.execute("SELECT COUNT(DISTINCT target_date) FROM forecasts")
days = cur.fetchone()[0]
print(f"Days Tested: {days}")
print()

# Overall accuracy by model
print("=" * 60)
print("OVERALL ACCURACY BY MODEL")
print("=" * 60)
print()

# Join forecasts with actuals to compute errors
cur.execute("""
    SELECT 
        f.source,
        COUNT(*) as n,
        AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f,
        SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 3 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_3f,
        MIN(ABS(f.forecast_high_f - a.actual_high_f)) as min_err,
        MAX(ABS(f.forecast_high_f - a.actual_high_f)) as max_err
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    GROUP BY f.source
    ORDER BY mae
""")

print(f"{'Model':<20} {'N':<8} {'MAE(°F)':<10} {'Within 2°F':<12} {'Within 3°F':<12}")
print("-" * 62)
for row in cur.fetchall():
    print(f"{row[0]:<20} {row[1]:<8} {row[2]:.2f}°F      {row[3]:.1f}%        {row[4]:.1f}%")
print()

# Accuracy by lead time bucket
print("=" * 60)
print("ACCURACY BY LEAD TIME (hours before resolution)")
print("=" * 60)
print()

# Check if lead_time_hours column exists
cur.execute("PRAGMA table_info(forecasts)")
cols = [c[1] for c in cur.fetchall()]
if 'lead_hours' in cols:
    cur.execute("""
        SELECT 
            f.source,
            CASE 
                WHEN f.lead_hours <= 12 THEN '0-12h'
                WHEN f.lead_hours <= 24 THEN '12-24h'
                WHEN f.lead_hours <= 36 THEN '24-36h'
                ELSE '36-48h'
            END as bucket,
            COUNT(*) as n,
            AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
            SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        WHERE f.lead_hours IS NOT NULL
        GROUP BY f.source, bucket
        ORDER BY f.source, bucket
    """)
    
    results = cur.fetchall()
    current_model = None
    for row in results:
        if row[0] != current_model:
            print(f"\n{row[0]}:")
            print(f"  {'Lead Time':<12} {'N':<8} {'MAE(°F)':<10} {'Within 2°F':<12}")
            print(f"  {'-'*42}")
            current_model = row[0]
        print(f"  {row[1]:<12} {row[2]:<8} {row[3]:.2f}°F      {row[4]:.1f}%")
else:
    print("(Lead time data not available)")
print()

# Accuracy by city
print("=" * 60)
print("ACCURACY BY CITY (Best Model for Each)")
print("=" * 60)
print()

cur.execute("""
    SELECT 
        f.city,
        f.source,
        COUNT(*) as n,
        AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
        SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    GROUP BY f.city, f.source
    ORDER BY f.city, mae
""")

results = cur.fetchall()
city_best = {}
for row in results:
    city = row[0]
    if city not in city_best:
        city_best[city] = row

print(f"{'City':<15} {'Best Model':<18} {'MAE(°F)':<10} {'Within 2°F':<12}")
print("-" * 55)
for city in sorted(city_best.keys()):
    row = city_best[city]
    print(f"{row[0]:<15} {row[1]:<18} {row[3]:.2f}°F      {row[4]:.1f}%")
print()

# US vs International
print("=" * 60)
print("US vs INTERNATIONAL CITIES")
print("=" * 60)
print()

us_cities = ['atlanta', 'chicago', 'dallas', 'los_angeles', 'miami', 'new_york', 'seattle']
intl_cities = ['london', 'seoul', 'toronto']

for region, cities in [('US Cities', us_cities), ('International', intl_cities)]:
    city_list = ','.join([f"'{c}'" for c in cities])
    cur.execute(f"""
        SELECT 
            f.source,
            AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae,
            SUM(CASE WHEN ABS(f.forecast_high_f - a.actual_high_f) <= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*) as within_2f
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        WHERE f.city IN ({city_list})
        GROUP BY f.source
        ORDER BY mae
    """)
    print(f"{region}:")
    for row in cur.fetchall():
        print(f"  {row[0]:<18} MAE: {row[1]:.2f}°F  Within 2°F: {row[2]:.1f}%")
    print()

# HRRR vs non-HRRR for US
print("=" * 60)
print("KEY FINDINGS")
print("=" * 60)
print()

# Best model overall
cur.execute("""
    SELECT f.source, AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    GROUP BY f.source
    ORDER BY mae
    LIMIT 1
""")
best = cur.fetchone()
print(f"1. Best Overall Model: {best[0]} ({best[1]:.2f}°F MAE)")

# Worst city
cur.execute("""
    SELECT f.city, AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    GROUP BY f.city
    ORDER BY mae DESC
    LIMIT 1
""")
worst = cur.fetchone()
print(f"2. Hardest City: {worst[0]} ({worst[1]:.2f}°F average MAE)")

# Best city
cur.execute("""
    SELECT f.city, AVG(ABS(f.forecast_high_f - a.actual_high_f)) as mae
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    GROUP BY f.city
    ORDER BY mae ASC
    LIMIT 1
""")
best_city = cur.fetchone()
print(f"3. Easiest City: {best_city[0]} ({best_city[1]:.2f}°F average MAE)")

conn.close()
