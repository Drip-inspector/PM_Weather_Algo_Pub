# -*- coding: utf-8 -*-
"""Fix Seoul position - it was a WIN, not a loss."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get Seoul trade details
cur.execute("""
    SELECT trade_id, shares, entry_price, status
    FROM trades WHERE bracket_title LIKE '%Seoul%February 13%'
""")
row = cur.fetchone()

if row:
    trade_id, shares, price, status = row
    shares = shares or 0
    price = price or 0
    
    # Calculate correct P&L (we WON)
    # Payout = shares * $1
    # Cost = shares * entry_price
    payout = shares * 1.0
    cost = shares * price
    pnl = payout - cost
    
    print(f"Seoul Feb 13 >=9C:")
    print(f"  Current status: {status}")
    print(f"  Shares: {shares:.2f}")
    print(f"  Entry price: ${price:.2f}")
    print(f"  Cost: ${cost:.2f}")
    print(f"  Payout: ${payout:.2f}")
    print(f"  P&L: ${pnl:+.2f}")
    print()
    
    # Update to WON
    cur.execute("""
        UPDATE trades 
        SET status = 'redeemed', realized_pnl = ?
        WHERE trade_id = ?
    """, (pnl, trade_id))
    conn.commit()
    print(f"Updated status: resolved_lost -> redeemed (WON)")
    print(f"Updated P&L: ${pnl:+.2f}")

# Final summary
print("\n" + "=" * 60)
cur.execute("""
    SELECT status, COUNT(*), 
           COALESCE(SUM(realized_pnl), 0)
    FROM trades 
    GROUP BY status
""")

total_pnl = 0
for row in cur.fetchall():
    status, count, pnl = row
    total_pnl += pnl or 0
    print(f"  {status}: {count} trades, P&L: ${pnl:+.2f}")

print(f"\n  TOTAL P&L: ${total_pnl:+.2f}")

conn.close()
