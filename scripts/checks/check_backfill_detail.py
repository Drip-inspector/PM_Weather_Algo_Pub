"""Check calibration backfill detail."""
import sqlite3

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
cur = conn.cursor()

print("=" * 70)
print("CALIBRATION BACKFILL STATUS")
print("=" * 70)

# Check by lead time
print("\nRecords by lead time:")
cur.execute("""
SELECT lead_days, COUNT(*) as cnt, 
       COUNT(DISTINCT city) as cities,
       MIN(target_date) as min_date,
       MAX(target_date) as max_date
FROM forecast_errors 
GROUP BY lead_days 
ORDER BY lead_days
""")
for row in cur.fetchall():
    print(f"  lead_{row[0]}d: {row[1]:5d} records | {row[2]} cities | {row[3]} to {row[4]}")

# Check by city for each lead time
print("\nRecords by city and lead time:")
cur.execute("""
SELECT city, lead_days, COUNT(*) as cnt
FROM forecast_errors 
GROUP BY city, lead_days
ORDER BY city, lead_days
""")

current_city = None
for row in cur.fetchall():
    if row[0] != current_city:
        current_city = row[0]
        print(f"\n  {current_city}:")
    print(f"    lead_{row[1]}d: {row[2]} records")

# Check sigma values by city and season for lead_1d
print("\n" + "=" * 70)
print("COMPUTED SIGMA VALUES (lead_1d, by season)")
print("=" * 70)

cur.execute("""
SELECT city, season, 
       COUNT(*) as n,
       AVG(error_c) as mean_err,
       AVG(error_c * error_c) as var_part
FROM forecast_errors 
WHERE lead_days = 1
GROUP BY city, season
ORDER BY city, season
""")

import math
for row in cur.fetchall():
    city, season, n, mean_err, var_part = row
    if n > 10:
        # Compute std dev
        variance = var_part - (mean_err ** 2)
        sigma = math.sqrt(variance) if variance > 0 else 0
        print(f"  {city:15s} | {season:8s} | n={n:4d} | sigma={sigma:.2f}C")

conn.close()
