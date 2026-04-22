import sqlite3
import os

db_path = 'backtest/backtest_results.db'
if not os.path.exists(db_path):
    print(f"Database not found: {db_path}")
    exit(1)

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Check tables
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [t[0] for t in cur.fetchall()]
print('Tables:', tables)
print()

# Check counts
for t in tables:
    cur.execute(f'SELECT COUNT(*) FROM {t}')
    print(f'{t}: {cur.fetchone()[0]} rows')
print()

# If forecasts table exists, analyze it
if 'forecasts' in tables:
    print("=== FORECAST ANALYSIS ===")
    
    # Count by source
    cur.execute("SELECT source, COUNT(*) FROM forecasts GROUP BY source")
    print("\nBy source:")
    for row in cur.fetchall():
        print(f"  {row[0]}: {row[1]}")
    
    # Count by city
    cur.execute("SELECT city, COUNT(*) FROM forecasts GROUP BY city ORDER BY COUNT(*) DESC")
    print("\nBy city:")
    for row in cur.fetchall():
        print(f"  {row[0]}: {row[1]}")
    
    # Date range
    cur.execute("SELECT MIN(target_date), MAX(target_date) FROM forecasts")
    dates = cur.fetchone()
    print(f"\nDate range: {dates[0]} to {dates[1]}")

# If actuals table exists
if 'actuals' in tables:
    print("\n=== ACTUALS ===")
    cur.execute("SELECT COUNT(*) FROM actuals")
    print(f"Total actuals: {cur.fetchone()[0]}")
    
    cur.execute("SELECT city, COUNT(*) FROM actuals GROUP BY city")
    print("\nActuals by city:")
    for row in cur.fetchall():
        print(f"  {row[0]}: {row[1]}")

conn.close()
