# -*- coding: utf-8 -*-
"""Fix Toronto -2C Feb 12 trade - shares weren't recorded from filled order."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("Fixing Toronto -2C Feb 12...")
print("=" * 60)

# Get the filled order details
cur.execute("""
    SELECT filled_shares, filled_price FROM orders
    WHERE trade_id IN (
        SELECT trade_id FROM trades 
        WHERE bracket_title LIKE '%Toronto%-2%February 12%'
    )
    AND status = 'filled'
""")

row = cur.fetchone()
if row:
    filled_shares, filled_price = row
    print(f"Order filled: {filled_shares} shares @ ${filled_price}")
    
    # Calculate cost and P&L
    cost = filled_shares * filled_price
    payout = filled_shares * 1.0  # Won, so $1 per share
    pnl = payout - cost
    
    print(f"Cost: ${cost:.2f}")
    print(f"Payout: ${payout:.2f}")
    print(f"P&L: ${pnl:+.2f}")
    
    # Update the trade
    cur.execute("""
        UPDATE trades 
        SET shares = ?, quantity = ?, realized_pnl = ?
        WHERE bracket_title LIKE '%Toronto%-2%February 12%'
    """, (filled_shares, cost, pnl))
    
    conn.commit()
    print(f"\nUpdated trade with {filled_shares} shares and P&L ${pnl:+.2f}")

# Verify
print("\n" + "=" * 60)
print("Verification:")
cur.execute("""
    SELECT bracket_title, shares, entry_price, realized_pnl, status
    FROM trades WHERE bracket_title LIKE '%Toronto%-2%February 12%'
""")
row = cur.fetchone()
if row:
    title, shares, price, pnl, status = row
    print(f"  Title: {title}")
    print(f"  Shares: {shares}")
    print(f"  Entry price: ${price}")
    print(f"  P&L: ${pnl:.2f}")
    print(f"  Status: {status}")

# Recalculate total P&L
print("\n" + "=" * 60)
print("Updated Total P&L:")
cur.execute("""
    SELECT status, COUNT(*), COALESCE(SUM(realized_pnl), 0)
    FROM trades WHERE status != 'open'
    GROUP BY status
""")

total = 0
for row in cur.fetchall():
    status, count, pnl = row
    pnl = pnl or 0
    total += pnl
    print(f"  {status}: {count} trades, P&L: ${pnl:+.2f}")

print(f"\n  TOTAL REALIZED P&L: ${total:+.2f}")

conn.close()
