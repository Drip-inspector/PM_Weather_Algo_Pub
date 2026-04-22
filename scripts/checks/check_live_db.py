import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Check tables
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cur.fetchall()]
print(f"Tables: {tables}")

# Check positions/trades
for table in tables:
    cur.execute(f"SELECT * FROM {table}")
    rows = cur.fetchall()
    print(f"\n{table}: {len(rows)} rows")
    if rows:
        cur.execute(f"PRAGMA table_info({table})")
        cols = [c[1] for c in cur.fetchall()]
        print(f"Columns: {cols}")
        for row in rows[:10]:  # First 10
            print(row)

conn.close()
