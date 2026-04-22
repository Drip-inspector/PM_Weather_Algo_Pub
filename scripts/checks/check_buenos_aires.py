import sqlite3
conn = sqlite3.connect('data/live_trading.db')

print("Buenos Aires trades in DB:")
rows = conn.execute(
    "SELECT bracket_title, status, timestamp, entry_price, shares FROM trades WHERE bracket_title LIKE '%Buenos%'"
).fetchall()

if rows:
    for r in rows:
        print(f"  {r}")
else:
    print("  (none found)")

print("\nAll trades:")
rows = conn.execute(
    "SELECT bracket_title, status, timestamp FROM trades ORDER BY timestamp DESC"
).fetchall()

for r in rows:
    print(f"  {r[1]:<10} | {r[2][:16]} | {r[0][:50]}")

conn.close()
