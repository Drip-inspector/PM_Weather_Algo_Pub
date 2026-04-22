"""Check Wellington forecast accuracy from backtest DB."""

import sqlite3

conn = sqlite3.connect('backtest/backtest_results.db')
cur = conn.cursor()

# Check table structures
print("=== Table Structures ===")
for table in ['forecasts', 'actuals', 'metrics']:
    cur.execute(f"PRAGMA table_info({table})")
    cols = [c[1] for c in cur.fetchall()]
    print(f"{table}: {cols}")

# Check for Wellington in forecasts
print("\n=== Wellington Forecasts ===")
cur.execute("SELECT DISTINCT city FROM forecasts")
cities = [c[0] for c in cur.fetchall()]
print(f"Cities in forecasts: {cities}")

# Get Wellington forecast data
cur.execute("""
    SELECT * FROM forecasts 
    WHERE city = 'wellington' 
    ORDER BY target_date DESC
    LIMIT 10
""")
rows = cur.fetchall()
cur.execute("PRAGMA table_info(forecasts)")
cols = [c[1] for c in cur.fetchall()]
print(f"\nColumns: {cols}")
for row in rows:
    print(row)

# Check actuals
print("\n=== Wellington Actuals ===")
cur.execute("SELECT DISTINCT city FROM actuals")
cities = [c[0] for c in cur.fetchall()]
print(f"Cities in actuals: {cities}")

cur.execute("""
    SELECT * FROM actuals 
    WHERE city = 'wellington' 
    ORDER BY date DESC
    LIMIT 10
""")
rows = cur.fetchall()
cur.execute("PRAGMA table_info(actuals)")
cols = [c[1] for c in cur.fetchall()]
print(f"\nColumns: {cols}")
for row in rows:
    print(row)

# Check metrics
print("\n=== Wellington Metrics ===")
cur.execute("""
    SELECT * FROM metrics 
    WHERE city = 'wellington'
""")
rows = cur.fetchall()
for row in rows:
    print(row)

conn.close()
