"""Clean up zombie positions - Feb 15 markets that already resolved."""
import sqlite3
from datetime import datetime
import re

db_path = 'data/live_trading.db'
conn = sqlite3.connect(db_path)
c = conn.cursor()

# Find Feb 15 zombie positions (market date passed)
c.execute("""
    SELECT trade_id, bracket_title, quantity, shares
    FROM trades 
    WHERE status = 'open' 
    AND (shares IS NULL OR shares <= 0.001)
    AND bracket_title LIKE '%February 15%'
""")
zombies = c.fetchall()

print(f"Cleaning up {len(zombies)} Feb 15 zombie positions:\n")

for z in zombies:
    trade_id, title, quantity, shares = z
    print(f"  - {title[:50]}...")
    
    # Mark as resolved (unknown - cleanup)
    c.execute("""
        UPDATE trades 
        SET status = 'resolved_cleanup',
            exit_time = ?
        WHERE trade_id = ?
    """, (datetime.utcnow().isoformat(), trade_id))
    print(f"    -> Marked as resolved_cleanup")

conn.commit()
print(f"\nCleaned up {len(zombies)} zombie positions.")
conn.close()
