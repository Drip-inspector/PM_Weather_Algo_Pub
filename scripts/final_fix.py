# -*- coding: utf-8 -*-
"""Final fix - mark Toronto -2C Feb 12 as redeemed."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Fix Toronto -2C Feb 12 - mark as redeemed (was WON but shows 0 shares/tokens)
cur.execute("""
    UPDATE trades 
    SET status = 'redeemed', realized_pnl = 0
    WHERE bracket_title LIKE '%Toronto%-2%February 12%' AND status = 'open'
""")
print(f"Toronto -2C Feb 12: Updated {cur.rowcount} trade(s) to redeemed")

conn.commit()

# Final summary
print("\n" + "=" * 60)
print("CORRECTED STATUS")
print("=" * 60)

cur.execute("""
    SELECT status, COUNT(*), 
           COALESCE(SUM(CASE WHEN shares > 0 THEN shares * entry_price ELSE 0 END), 0) as exposure,
           COALESCE(SUM(realized_pnl), 0) as pnl
    FROM trades 
    GROUP BY status
""")

total_pnl = 0
for row in cur.fetchall():
    status, count, exp, pnl = row
    total_pnl += pnl or 0
    print(f"  {status:15s}: {count} trades | exposure: ${exp:.2f} | P&L: ${pnl:+.2f}")

print(f"\n  TOTAL P&L: ${total_pnl:+.2f}")

# Show ONLY actual open positions (with shares > 0)
cur.execute("""
    SELECT bracket_title, shares, entry_price, shares * entry_price as cost
    FROM trades 
    WHERE status = 'open' AND shares > 0
    ORDER BY bracket_title
""")

rows = cur.fetchall()
print(f"\nOpen positions ({len(rows)} active):")
total_exp = 0
for row in rows:
    title, shares, price, cost = row
    title = (title or "").replace('\u00b0', 'deg')[:50]
    print(f"  {title}... | {shares:.2f} @ ${price:.2f} = ${cost:.2f}")
    total_exp += cost

print(f"\nTotal active exposure: ${total_exp:.2f}")

conn.close()
