"""Fix incorrectly marked positions.

Buenos Aires and London Feb 15 were marked resolved_unknown but are still open.
"""

import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')

# Check what's marked as resolved_unknown
print("Positions marked 'resolved_unknown':")
rows = conn.execute("""
    SELECT trade_id, bracket_title, status, entry_price, shares
    FROM trades 
    WHERE status = 'resolved_unknown'
""").fetchall()

for r in rows:
    print(f"  {r[1][:50]}...")
    print(f"    Entry: ${r[3]:.4f}, Shares: {r[4]}")

print("\n" + "="*60)
print("FIXING: Re-opening positions that were incorrectly marked")
print("="*60)

# These Feb 15/16 positions should still be open if PM shows them
positions_to_reopen = [
    ("Buenos Aires", "February 15"),
    ("Buenos Aires", "February 16"),
    ("London", "February 15"),
]

for city, date in positions_to_reopen:
    # Check if position exists and is marked resolved_unknown
    cursor = conn.execute("""
        SELECT trade_id, bracket_title 
        FROM trades 
        WHERE bracket_title LIKE ? AND bracket_title LIKE ? AND status = 'resolved_unknown'
    """, (f"%{city}%", f"%{date}%"))
    
    for row in cursor.fetchall():
        trade_id, title = row
        print(f"\nReopening: {title[:60]}")
        
        conn.execute("""
            UPDATE trades 
            SET status = 'open', realized_pnl = NULL, exit_time = NULL
            WHERE trade_id = ?
        """, (trade_id,))
        print(f"  [OK] Marked as 'open'")

conn.commit()

# Verify
print("\n" + "="*60)
print("VERIFICATION - Current open positions:")
print("="*60)

rows = conn.execute("""
    SELECT bracket_title, status, entry_price, shares
    FROM trades 
    WHERE status = 'open'
    ORDER BY timestamp DESC
""").fetchall()

total_exposure = 0
for r in rows:
    cost = (r[2] or 0) * (r[3] or 0)
    total_exposure += cost
    print(f"  {r[0][:50]}...")
    print(f"    Entry: ${r[2]:.4f}, Shares: {r[3]:.2f}, Cost: ${cost:.2f}")

print(f"\nTotal exposure: ${total_exposure:.2f}")

conn.close()
