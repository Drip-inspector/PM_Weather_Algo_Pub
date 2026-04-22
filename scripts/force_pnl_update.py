#!/usr/bin/env python3
"""Force P&L update for resolved positions."""
import sqlite3
import requests
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get all open trades
cur.execute("""
    SELECT trade_id, bracket_id, bracket_title, direction, shares, entry_price, entry_cost_usd 
    FROM trades 
    WHERE status NOT IN ('closed', 'redeemed')
""")
open_trades = cur.fetchall()

print(f"Checking {len(open_trades)} open positions for resolution...\n")

for trade in open_trades:
    trade_id, bracket_id, title, direction, shares, entry_price, cost = trade
    
    # Query Polymarket for resolution status
    try:
        resp = requests.get(f"https://gamma-api.polymarket.com/markets/{bracket_id}", timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            resolved = data.get('resolved', False)
            outcome = data.get('outcome')
            winner = data.get('winner')
            
            print(f"{title[:60]}...")
            print(f"  Shares: {shares:.2f}, Entry: ${entry_price:.2f}")
            print(f"  Resolved: {resolved}, Outcome: {outcome}, Winner: {winner}")
            
            if resolved and shares > 0:
                # Calculate P&L
                # BUY_NO means we win if outcome is "No" (0) or winner is not this bracket
                if direction == 'BUY_NO':
                    # We win if the bracket did NOT hit
                    we_win = outcome == 'No' or outcome == '0' or (winner and winner != bracket_id)
                else:
                    # BUY_YES - we win if bracket hit
                    we_win = outcome == 'Yes' or outcome == '1' or winner == bracket_id
                
                if we_win:
                    # Win: get back 1.0 per share
                    pnl = shares * 1.0 - (shares * entry_price)
                    status = 'WIN'
                else:
                    # Loss: get back 0
                    pnl = -(shares * entry_price)
                    status = 'LOSS'
                
                print(f"  >>> {status}: P&L = ${pnl:.2f}")
                
                # Update database
                cur.execute("""
                    UPDATE trades 
                    SET status = 'redeemed', 
                        realized_pnl = ?,
                        exit_time = ?
                    WHERE trade_id = ?
                """, (pnl, datetime.utcnow().isoformat(), trade_id))
                conn.commit()
                print(f"  >>> Updated DB")
            print()
    except Exception as e:
        print(f"  Error checking {bracket_id}: {e}")

# Show final P&L
cur.execute("SELECT SUM(realized_pnl) FROM trades WHERE status IN ('closed', 'redeemed')")
total_pnl = cur.fetchone()[0] or 0
print(f"\n=== TOTAL REALIZED P&L: ${total_pnl:.2f} ===")

# Show all closed trades
cur.execute("""
    SELECT bracket_title, realized_pnl, exit_time 
    FROM trades 
    WHERE status IN ('closed', 'redeemed') 
    ORDER BY exit_time DESC
""")
closed = cur.fetchall()
print(f"\nClosed trades ({len(closed)}):")
for c in closed:
    status = 'WIN' if c[1] > 0 else 'LOSS'
    print(f"  [{status}] {c[0][:50]}... ${c[1]:.2f}")

conn.close()
