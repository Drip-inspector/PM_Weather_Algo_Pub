import sqlite3

# Check live_trading.db
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get table schema
cur.execute("PRAGMA table_info(trades)")
print("Trades columns:")
for col in cur.fetchall():
    print(f"  {col}")

# Get all Seoul trades
cur.execute("SELECT * FROM trades WHERE market_question LIKE '%Seoul%' ORDER BY created_at DESC")
cols = [d[0] for d in cur.description]
rows = cur.fetchall()

print()
print(f"Found {len(rows)} Seoul trades")
for row in rows:
    print()
    print("-"*40)
    for i, col in enumerate(cols):
        print(f"  {col}: {row[i]}")

conn.close()
