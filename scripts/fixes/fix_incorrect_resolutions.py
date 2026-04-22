"""Fix trades incorrectly marked as resolved."""
import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# These Feb 17/18 markets are NOT resolved yet - they were incorrectly marked
incorrect_resolutions = [
    "Seattle be between 46-47",  # Feb 17 - not resolved
    "Dallas be between 78-79",   # Feb 18 - not resolved
]

print("=== FIXING INCORRECT RESOLUTIONS ===\n")

for pattern in incorrect_resolutions:
    cur.execute('''
        SELECT trade_id, bracket_title, status, shares, entry_price
        FROM trades
        WHERE bracket_title LIKE ? AND status != 'open'
    ''', (f'%{pattern}%',))
    
    for row in cur.fetchall():
        trade_id, title, status, shares, entry = row
        print(f"Found: {title[:50]}...")
        print(f"  Current status: {status}")
        
        # Only fix if it has shares (meaning position still exists)
        if shares and shares > 0:
            print(f"  -> Reverting to 'open' (has {shares:.1f} shares)")
            cur.execute('''
                UPDATE trades 
                SET status = 'open', realized_pnl = NULL, exit_time = NULL, exit_price = NULL
                WHERE trade_id = ?
            ''', (trade_id,))
        else:
            print(f"  -> Keeping as {status} (0 shares)")
        print()

conn.commit()

# Show current open positions
print("=== CURRENT OPEN POSITIONS ===")
cur.execute('SELECT bracket_title, shares, entry_price FROM trades WHERE status = "open"')
for row in cur.fetchall():
    print(f"  {row[0][:50]}... | {row[1]:.1f} shares @ ${row[2]:.2f}")

conn.close()
