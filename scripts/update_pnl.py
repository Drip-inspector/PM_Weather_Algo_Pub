#!/usr/bin/env python3
"""Update P&L for recently claimed positions."""
import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Update the 3 positions that just got claimed (from Polymarket screenshot)
updates = [
    ('1368994', 5.81, 'Dallas 66-67F Feb 14'),
    ('1365600', 6.09, 'Toronto 2C Feb 13'),
    ('1365596', 6.66, 'Toronto 0C Feb 13'),
]

now = datetime.utcnow().isoformat()

for bracket_id, pnl, name in updates:
    cur.execute("""
        UPDATE trades 
        SET status = 'redeemed', realized_pnl = ?, exit_time = ?
        WHERE bracket_id = ?
    """, (pnl, now, bracket_id))
    rows = cur.rowcount
    print(f"Updated {name}: +${pnl:.2f} ({rows} rows)")

conn.commit()

# Get total P&L now
cur.execute("SELECT SUM(realized_pnl) FROM trades WHERE status IN ('closed', 'redeemed')")
total = cur.fetchone()[0] or 0
print(f"\n=== TOTAL REALIZED P&L: ${total:.2f} ===")

# List all closed positions
print("\nAll closed positions:")
cur.execute("""
    SELECT bracket_title, realized_pnl, status 
    FROM trades 
    WHERE status IN ('closed', 'redeemed') 
    ORDER BY exit_time DESC
""")
for row in cur.fetchall():
    status = "WIN" if row[1] > 0 else "LOSS"
    print(f"  [{status}] {row[0][:50]}... ${row[1]:.2f}")

conn.close()
