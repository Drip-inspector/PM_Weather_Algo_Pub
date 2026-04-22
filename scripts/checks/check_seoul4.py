import sqlite3

# Check live_trading.db
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get all Seoul trades
cur.execute("SELECT * FROM trades WHERE bracket_title LIKE '%Seoul%' ORDER BY timestamp DESC")
cols = [d[0] for d in cur.description]
rows = cur.fetchall()

print(f"Found {len(rows)} Seoul trades in live_trading.db")
for row in rows:
    print()
    print("-"*40)
    for i, col in enumerate(cols):
        val = row[i]
        # Truncate long values
        if isinstance(val, str) and len(val) > 100:
            val = val[:100] + "..."
        print(f"  {col}: {val}")

# Also check what Feb 15 positions exist
print()
print("="*60)
print("ALL OPEN TRADES (status='open')")
print("="*60)

cur.execute("SELECT bracket_title, direction, entry_price, quantity, status, timestamp FROM trades WHERE status='open' ORDER BY timestamp DESC")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
