"""Show live positions."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Get open positions with non-zero quantity
cur.execute('''
    SELECT bracket_title, direction, 
           COALESCE(entry_price, 0) as entry_price, 
           COALESCE(quantity, 0) as quantity, 
           COALESCE(shares, 0) as shares, 
           timestamp
    FROM trades 
    WHERE status = 'open' AND COALESCE(quantity, 0) > 0
    ORDER BY timestamp DESC
''')
rows = cur.fetchall()

print('=' * 90)
print('LIVE POSITIONS (Weather Algo)')
print('=' * 90)
print(f"{'Side':4} | {'Cost':>7} | {'Shares':>7} | {'Entry':>6} | Market")
print('-' * 90)

total = 0
for row in rows:
    title, direction, price, qty, shares, ts = row
    if shares == 0 and price > 0:
        shares = qty / price
    side = 'NO' if 'NO' in direction else 'YES'
    short_title = title[:55] if len(title) > 55 else title
    print(f"{side:4} | ${qty:>6.2f} | {shares:>6.1f}  | ${price:.3f} | {short_title}")
    total += qty

print('=' * 90)
print(f'Total Live Exposure: ${total:.2f}')

# Get closed positions
cur.execute('''
    SELECT bracket_title, direction, 
           COALESCE(realized_pnl, 0) as pnl
    FROM trades 
    WHERE status = 'closed'
''')
closed = cur.fetchall()
total_pnl = sum(r[2] for r in closed)
wins = sum(1 for r in closed if r[2] > 0)
losses = sum(1 for r in closed if r[2] <= 0)
print(f'Realized P&L: ${total_pnl:.2f} ({wins}W / {losses}L)')

conn.close()
