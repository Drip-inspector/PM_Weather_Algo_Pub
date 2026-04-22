import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute('SELECT bracket_title, shares, entry_price, quantity, entry_cost_usd FROM trades WHERE status = "open"')
print('Bracket | Shares | Entry | quantity | entry_cost_usd')
print('-' * 80)
total_qty = 0
total_entry_cost = 0
for row in cur.fetchall():
    title = row[0][:40] if row[0] else 'N/A'
    qty = row[3] or 0
    entry_cost = row[4] or 0
    total_qty += qty
    total_entry_cost += entry_cost
    print(f'{title}... | {row[1]:.2f} | ${row[2]:.2f} | ${qty:.2f} | ${entry_cost:.2f}')
print('-' * 80)
print(f'Total quantity: ${total_qty:.2f}')
print(f'Total entry_cost_usd: ${total_entry_cost:.2f}')
print(f'\nPolymarket shows: $34.69 total bet')
conn.close()
