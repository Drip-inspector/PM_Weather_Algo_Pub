import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("PRAGMA table_info(trades)")
print("COLUMNS:", [r[1] for r in cur.fetchall()])

cur.execute("SELECT bracket_title, quantity, entry_cost_usd, shares, entry_price, status FROM trades WHERE status = 'open' LIMIT 5")
print("\nSAMPLE DATA:")
for row in cur.fetchall():
    print(f"  {row[0][:40]}...")
    print(f"    quantity={row[1]}, entry_cost_usd={row[2]}, shares={row[3]}, entry_price={row[4]}")

cur.execute("SELECT SUM(quantity) as qty_total, SUM(entry_cost_usd) as cost_total FROM trades WHERE status = 'open'")
row = cur.fetchone()
print(f"\nEXPOSURE CALCULATIONS:")
print(f"  SUM(quantity): ${row[0]:.2f}" if row[0] else "  SUM(quantity): None")
print(f"  SUM(entry_cost_usd): ${row[1]:.2f}" if row[1] else "  SUM(entry_cost_usd): None")
