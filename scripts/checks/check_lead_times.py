"""Check what lead time data we have."""
import sqlite3
from pathlib import Path

db_path = Path("data/calibration/seasonal_calibration.db")
conn = sqlite3.connect(db_path)
c = conn.cursor()

# Check tables
c.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = c.fetchall()
print("Tables:", [t[0] for t in tables])

# Check records by lead time
c.execute("""
    SELECT lead_days, COUNT(*), AVG(ABS(error_c)) as mae, 
           MIN(target_date), MAX(target_date)
    FROM forecast_errors 
    GROUP BY lead_days
""")
print("\nRecords by lead time:")
print(f"{'Lead':<6} {'Count':<8} {'MAE':<8} {'Date Range'}")
print("-" * 50)
for row in c.fetchall():
    lead, cnt, mae, min_d, max_d = row
    print(f"{lead}d     {cnt:<8} {mae:.2f}C    {min_d} to {max_d}")

# Check records by city and lead
print("\nRecords by city and lead time:")
c.execute("""
    SELECT city, lead_days, COUNT(*), 
           AVG(ABS(error_c)) as mae,
           SQRT(AVG(error_c * error_c)) as rmse
    FROM forecast_errors 
    GROUP BY city, lead_days
    ORDER BY city, lead_days
""")
current_city = None
for row in c.fetchall():
    city, lead, cnt, mae, rmse = row
    if city != current_city:
        print(f"\n{city}:")
        current_city = city
    print(f"  {lead}d: {cnt} records, MAE={mae:.2f}C, RMSE={rmse:.2f}C")

conn.close()
