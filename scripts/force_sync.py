#!/usr/bin/env python3
"""Force sync DB with actual CSV/on-chain data."""
import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Actual data from Polymarket CSV export
# Format: (bracket_title_match, cost, shares, redeem_amount, status)
csv_data = [
    # Redeemed WINS
    ("Toronto be -2", 4.9977, 6.17, 6.17, "redeemed"),      # P&L: +1.17
    ("Dallas be between 76-77", 4.9998, 6.41, 6.41, "redeemed"),  # P&L: +1.41
    ("Dallas be between 78-79", 5.0567, 6.17, 6.17, "redeemed"),  # P&L: +1.11
    ("Toronto be 2", 4.9938, 6.09, 6.09, "redeemed"),       # P&L: +1.10
    ("Toronto be 0", 4.995, 6.66, 6.66, "redeemed"),        # P&L: +1.67
    ("Dallas be between 66-67", 4.9966, 5.81, 5.8099, "redeemed"), # P&L: +0.81
    
    # Redeemed LOSS
    ("Seoul be 9", 5.0116, 6.84, 0, "resolved_lost"),       # P&L: -5.01
    
    # Still OPEN
    ("New York City be between 42-43", 4.995, 6.66, None, "open"),
    ("New York City be between 46-47", 4.998, 5.88, None, "open"),
    ("Atlanta be between 64-65", 4.9932, 6.84, None, "open"),
    ("Atlanta be 66", 4.998, 5.95, None, "open"),
    ("Toronto be 4", 4.998, 5.95, None, "open"),
]

print("=== UPDATING DATABASE WITH CSV DATA ===\n")

total_realized = 0
total_cost = 0

for title_match, cost, shares, redeem, status in csv_data:
    # Find matching trade
    cur.execute("SELECT trade_id, bracket_title, entry_price, shares FROM trades WHERE bracket_title LIKE ?", 
                (f"%{title_match}%",))
    row = cur.fetchone()
    
    if not row:
        print(f"NOT FOUND: {title_match}")
        continue
    
    trade_id, full_title, old_price, old_shares = row
    
    # Calculate correct entry price from cost/shares
    entry_price = cost / shares if shares > 0 else 0
    
    # Calculate P&L if redeemed
    if redeem is not None:
        pnl = redeem - cost
        total_realized += pnl
        exit_time = datetime.utcnow().isoformat()
    else:
        pnl = None
        exit_time = None
        total_cost += cost
    
    # Update trade
    cur.execute("""
        UPDATE trades SET
            entry_price = ?,
            shares = ?,
            entry_cost_usd = ?,
            status = ?,
            realized_pnl = ?,
            exit_time = ?
        WHERE trade_id = ?
    """, (entry_price, shares, cost, status, pnl, exit_time, trade_id))
    
    pnl_str = f"${pnl:+.2f}" if pnl is not None else "OPEN"
    print(f"[{status.upper()}] {full_title[:50]}...")
    print(f"  Cost: ${cost:.2f} | Shares: {shares:.2f} | Entry: ${entry_price:.3f} | P&L: {pnl_str}")

conn.commit()

print(f"\n{'='*60}")
print(f"TOTAL REALIZED P&L: ${total_realized:.2f}")
print(f"OPEN POSITION COST: ${total_cost:.2f}")
print(f"{'='*60}")

# Verify totals
cur.execute("SELECT SUM(realized_pnl) FROM trades WHERE realized_pnl IS NOT NULL")
db_total = cur.fetchone()[0] or 0
print(f"\nDB Total P&L: ${db_total:.2f}")

cur.execute("SELECT COUNT(*) FROM trades WHERE status = 'open'")
open_count = cur.fetchone()[0]
print(f"Open positions: {open_count}")

conn.close()
print("\nDatabase updated!")
