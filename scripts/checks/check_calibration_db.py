"""Check calibration database schema and date ranges."""
import sqlite3

conn = sqlite3.connect('data/calibration/calibration.db')
c = conn.cursor()

# Check schema
print("=== SCHEMA ===")
c.execute("SELECT name, sql FROM sqlite_master WHERE type='table'")
for name, sql in c.fetchall():
    print(f"\n{name}:")
    print(sql)

# Check date ranges
print("\n\n=== DATE RANGES ===")
c.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [row[0] for row in c.fetchall()]

for table in tables:
    c.execute(f"SELECT * FROM {table} LIMIT 1")
    cols = [d[0] for d in c.description]
    print(f"\n{table} columns: {cols}")
    
    # Find date columns
    date_cols = [col for col in cols if 'date' in col.lower()]
    for col in date_cols:
        c.execute(f"SELECT MIN({col}), MAX({col}), COUNT(*) FROM {table}")
        min_v, max_v, count = c.fetchone()
        print(f"  {col}: {min_v} to {max_v} ({count} rows)")

conn.close()
