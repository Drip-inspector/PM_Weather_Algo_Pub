import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print('=== RESOLVED TRADES ===')
cur.execute('SELECT bracket_title, status, realized_pnl, exit_time FROM trades WHERE status != "open" ORDER BY exit_time DESC LIMIT 10')
for row in cur.fetchall():
    print(f'{row[0][:50]}...')
    print(f'  Status: {row[1]} | PnL: ${row[2] or 0:.2f} | Exit: {row[3]}')
    print()

print('=== OPEN TRADES (should not include London/Toronto Feb 16) ===')
cur.execute('SELECT bracket_title, shares, entry_price FROM trades WHERE status = "open"')
for row in cur.fetchall():
    print(f'{row[0][:55]}... | {row[1]:.2f} shares @ ${row[2]:.2f}')

conn.close()
