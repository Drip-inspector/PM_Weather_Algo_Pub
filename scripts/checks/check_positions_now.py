"""Check current live positions."""
import sqlite3

print("=" * 70)
print("LIVE TRADING DATABASE")
print("=" * 70)

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get tables
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cur.fetchall()]
print(f"Tables: {tables}")

# Check positions
for table in tables:
    cur.execute(f"PRAGMA table_info({table})")
    cols = [r[1] for r in cur.fetchall()]
    print(f"\n{table} columns: {cols}")
    
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    count = cur.fetchone()[0]
    print(f"  {count} rows")

# Show positions
print("\n" + "=" * 70)
print("OPEN POSITIONS")
print("=" * 70)
if 'positions' in tables:
    cur.execute("SELECT * FROM positions WHERE status='OPEN'")
    for row in cur.fetchall():
        print(row)

conn.close()
