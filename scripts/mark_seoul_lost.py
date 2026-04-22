# -*- coding: utf-8 -*-
"""Mark Seoul position as lost."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get Seoul trade details first
cur.execute("SELECT trade_id, shares, entry_price FROM trades WHERE bracket_title LIKE '%Seoul%' AND status = 'open'")
seoul = cur.fetchone()

if seoul:
    trade_id, shares, price = seoul
    pnl = -(shares * price)  # Lost entire investment
    
    cur.execute("""
        UPDATE trades 
        SET status = 'resolved_lost', 
            realized_pnl = ?
        WHERE trade_id = ?
    """, (pnl, trade_id))
    conn.commit()
    print(f"Seoul marked as LOST: P&L ${pnl:.2f}")
else:
    print("Seoul trade not found or already resolved")

# Recalculate exposure
cur.execute("SELECT COALESCE(SUM(shares * entry_price), 0) FROM trades WHERE status = 'open'")
new_exp = cur.fetchone()[0]
print(f"New OPEN exposure: ${new_exp:.2f}")

# Show updated summary
cur.execute("SELECT status, COUNT(*), COALESCE(SUM(shares * entry_price), 0) FROM trades GROUP BY status")
print("\nUpdated status summary:")
for row in cur.fetchall():
    status, count, exp = row
    print(f"  {status}: {count} trades, ${exp:.2f}")

conn.close()
