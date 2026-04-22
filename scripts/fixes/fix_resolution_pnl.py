"""Fix resolution P&L for Feb 16 wins that were incorrectly recorded."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("=== CHECKING RESOLVED TRADES ===")

# Get all resolved trades with $0 PnL that should be wins
cur.execute('''
    SELECT trade_id, bracket_title, status, realized_pnl, shares, entry_price 
    FROM trades 
    WHERE status IN ('resolved_chain_sync', 'resolved_cleanup') 
    AND realized_pnl = 0
''')

rows = cur.fetchall()
print(f"Found {len(rows)} resolved trades with $0 PnL:")

for row in rows:
    trade_id, title, status, pnl, shares, entry_price = row
    cost = (shares or 0) * (entry_price or 0)
    
    print(f"\n{title[:60]}...")
    print(f"  Status: {status} | Shares: {shares} | Entry: ${entry_price}")
    print(f"  Cost basis: ${cost:.2f}")
    
    # For NO positions that won: profit = shares * $1 - cost
    # If we held NO and it resolved NO (we won), we get $1 per share
    if shares and shares > 0:
        potential_profit = shares * 1.0 - cost
        print(f"  If WIN (NO resolved NO): profit would be ${potential_profit:.2f}")

# Check London Feb 16 and Toronto Feb 16 specifically
print("\n=== FIXING FEB 16 WINS ===")

# London 11C Feb 16 - we bet NO, it resolved NO (actual was 10C)
# Toronto 5C or higher Feb 16 - we bet NO, it resolved NO (actual was 4C)

fixes = [
    # (partial title match, expected profit calculation notes)
    ("London be 11", "NO won - actual was 10C"),
    ("Toronto be 5°C or higher on February 16", "NO won - actual was 4C"),
]

for title_match, note in fixes:
    cur.execute('''
        SELECT trade_id, bracket_title, shares, entry_price, realized_pnl, status
        FROM trades
        WHERE bracket_title LIKE ? AND status IN ('resolved_chain_sync', 'resolved_cleanup', 'closed')
    ''', (f'%{title_match}%',))
    
    matches = cur.fetchall()
    for match in matches:
        trade_id, title, shares, entry, pnl, status = match
        if shares and entry:
            cost = shares * entry
            # NO wins pay $1 per share
            profit = shares * 1.0 - cost
            print(f"\nFIXING: {title[:50]}...")
            print(f"  Old PnL: ${pnl or 0:.2f} -> New PnL: ${profit:.2f}")
            print(f"  Note: {note}")
            
            # Update the record
            cur.execute('''
                UPDATE trades 
                SET realized_pnl = ?, status = 'won'
                WHERE trade_id = ?
            ''', (profit, trade_id))

conn.commit()

# Show updated stats
print("\n=== UPDATED WIN/LOSS STATS ===")
cur.execute('SELECT status, COUNT(*), SUM(realized_pnl) FROM trades WHERE status != "open" GROUP BY status')
for row in cur.fetchall():
    print(f"  {row[0]}: {row[1]} trades, ${row[2] or 0:.2f} PnL")

cur.execute('SELECT SUM(realized_pnl) FROM trades WHERE status != "open"')
total_pnl = cur.fetchone()[0] or 0
print(f"\nTotal Realized P&L: ${total_pnl:.2f}")

conn.close()
