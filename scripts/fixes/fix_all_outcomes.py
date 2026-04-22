# -*- coding: utf-8 -*-
"""Fix all trade outcomes based on actual resolutions."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("=" * 70)
print("CORRECTING ALL TRADE OUTCOMES")
print("=" * 70)

# Seoul: LOST (8.89C rounds to 9C, so >=9C resolved YES)
# We held NO, so we LOST
cur.execute("""
    SELECT trade_id, shares, entry_price FROM trades 
    WHERE bracket_title LIKE '%Seoul%February 13%'
""")
row = cur.fetchone()
if row:
    trade_id, shares, price = row
    shares = shares or 0
    price = price or 0
    pnl = -(shares * price)  # Total loss
    
    cur.execute("""
        UPDATE trades SET status = 'resolved_lost', realized_pnl = ?
        WHERE trade_id = ?
    """, (pnl, trade_id))
    print(f"Seoul Feb 13: LOST (8.89C rounds to 9C)")
    print(f"  P&L: ${pnl:.2f}")

conn.commit()

# Summary of all trades
print("\n" + "=" * 70)
print("FINAL TRADE SUMMARY")
print("=" * 70)

cur.execute("""
    SELECT bracket_title, direction, shares, entry_price, status, realized_pnl
    FROM trades
    ORDER BY bracket_title
""")

total_realized = 0
total_cost = 0

for row in cur.fetchall():
    title, direction, shares, price, status, pnl = row
    title = (title or "").replace('\u00b0', 'deg')[:45]
    shares = shares or 0
    price = price or 0
    cost = shares * price
    pnl = pnl or 0
    
    if status not in ('open',):
        total_realized += pnl
    total_cost += cost
    
    status_emoji = {
        'redeemed': '[WIN]',
        'resolved_won': '[WIN]',
        'resolved_lost': '[LOSS]',
        'open': '[OPEN]'
    }.get(status, f'[{status}]')
    
    print(f"\n{status_emoji} {title}...")
    print(f"    {shares:.2f} shares @ ${price:.2f} = ${cost:.2f}")
    if pnl != 0:
        print(f"    P&L: ${pnl:+.2f}")

print("\n" + "=" * 70)
print("TOTALS")
print("=" * 70)

# Count by status
cur.execute("""
    SELECT status, COUNT(*), COALESCE(SUM(realized_pnl), 0)
    FROM trades GROUP BY status
""")
for row in cur.fetchall():
    status, count, pnl = row
    pnl = pnl or 0
    print(f"  {status}: {count} trades, P&L: ${pnl:+.2f}")

# Calculate true P&L
cur.execute("SELECT COALESCE(SUM(realized_pnl), 0) FROM trades WHERE status != 'open'")
total_realized = cur.fetchone()[0] or 0

print(f"\n  Total realized P&L: ${total_realized:+.2f}")

conn.close()
