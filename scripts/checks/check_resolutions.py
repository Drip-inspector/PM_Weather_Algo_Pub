"""Check zombie positions - markets that should have resolved."""
import sqlite3
from datetime import datetime

db_path = 'data/live_trading.db'
conn = sqlite3.connect(db_path)
c = conn.cursor()

# Find zombie positions
c.execute("""
    SELECT trade_id, bracket_title, direction, quantity, shares, clob_token_id
    FROM trades 
    WHERE status = 'open' AND (shares IS NULL OR shares <= 0.001)
""")
zombies = c.fetchall()

print(f"Found {len(zombies)} zombie positions:\n")

for z in zombies:
    trade_id, title, direction, quantity, shares, token_id = z
    print(f"{title[:60]}...")
    print(f"  direction: {direction}, cost: ${quantity:.2f}, shares: {shares}")
    print(f"  token_id: {token_id[:20] if token_id else 'None'}...")
    
    # Check if market date has passed
    import re
    date_match = re.search(r'February (\d+)', title)
    if date_match:
        day = int(date_match.group(1))
        today = datetime.utcnow().day
        if day < today:
            print(f"  => Market date (Feb {day}) has passed - should be resolved")
        else:
            print(f"  => Market date (Feb {day}) - still active?")
    print()
