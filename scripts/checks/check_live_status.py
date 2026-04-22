#!/usr/bin/env python3
"""Quick check of live trading status."""
import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get open positions (not closed/redeemed)
cur.execute("SELECT bracket_title, direction, shares, entry_price, status FROM trades WHERE status NOT IN ('closed', 'redeemed') ORDER BY timestamp DESC")
positions = cur.fetchall()
print('=== LIVE OPEN POSITIONS ===')
total_exposure = 0
for p in positions:
    cost = p[2] * p[3]
    total_exposure += cost
    print(f"  {p[0][:65]}")
    print(f"    {p[1]} | {p[2]:.2f} shares @ ${p[3]:.2f} = ${cost:.2f}")
print(f"\nTotal Exposure: ${total_exposure:.2f}")
print(f"Open positions: {len(positions)}")

# Get recently closed/redeemed
cur.execute("SELECT bracket_title, status, realized_pnl FROM trades WHERE status IN ('closed', 'redeemed') ORDER BY exit_time DESC LIMIT 10")
closed = cur.fetchall()
print('\n=== RECENTLY CLOSED/REDEEMED ===')
total_pnl = 0
for p in closed:
    pnl = p[2] if p[2] else 0
    total_pnl += pnl
    status_str = 'WIN' if pnl > 0 else 'LOSS' if pnl < 0 else 'PENDING'
    print(f"  [{status_str}] {p[0][:50]}... | ${pnl:.2f}")
print(f"\nTotal Realized P&L: ${total_pnl:.2f}")

conn.close()
