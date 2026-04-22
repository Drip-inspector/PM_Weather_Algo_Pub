import sqlite3

conn = sqlite3.connect('data/paper_trading.db')
cur = conn.cursor()
cur.execute("SELECT bracket_title, direction, entry_price, quantity, shares FROM trades WHERE status='open' ORDER BY quantity DESC")

total = 0
print("OPEN POSITIONS:")
print("-" * 70)
for row in cur.fetchall():
    title = row[0][:55]
    direction = row[1]
    entry = row[2]
    usd = row[3]
    shares = row[4] or usd/entry
    total += usd
    print(f"{title}")
    print(f"  {direction} | Entry: ${entry:.2f} | ${usd:.2f} ({shares:.1f} shares)")
    print()

print("-" * 70)
print(f"TOTAL EXPOSURE: ${total:.2f}")
conn.close()
