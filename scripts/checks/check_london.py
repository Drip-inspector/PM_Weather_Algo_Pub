import sqlite3
conn = sqlite3.connect('data/live_trading.db')

print("London 11C trades in DB:")
rows = conn.execute(
    "SELECT bracket_title, status, timestamp, entry_price, shares FROM trades WHERE bracket_title LIKE '%London%11%'"
).fetchall()

for r in rows:
    print(f"  Status: {r[1]}")
    print(f"  Title: {r[0]}")
    print(f"  Time: {r[2]}")
    print(f"  Entry: ${r[3]:.4f}, Shares: {r[4]}")
    print()

conn.close()
