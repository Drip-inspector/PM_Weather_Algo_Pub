"""Check database tables and positions."""
import sqlite3

print("Live trades database tables:")
conn = sqlite3.connect('data/live_trades.db')
cur = conn.cursor()
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cur.fetchall()]
print(f"  Tables: {tables}")

for table in tables:
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    count = cur.fetchone()[0]
    print(f"  {table}: {count} rows")
    
    # Show schema
    cur.execute(f"PRAGMA table_info({table})")
    cols = [r[1] for r in cur.fetchall()]
    print(f"    Columns: {cols}")

# Show all position data
print("\nAll positions:")
cur.execute("SELECT * FROM live_positions")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
