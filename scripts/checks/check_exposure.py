import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT bracket_title, entry_cost_usd, shares, entry_price, status FROM trades WHERE status = 'open' ORDER BY timestamp DESC")
total = 0
print('OPEN POSITIONS:')
for row in cur.fetchall():
    cost = row[1] if row[1] else (row[2] * row[3] if row[3] else row[2] * 0.80)
    total += cost
    print(f'  ${cost:.2f} - {row[0][:55]}...')
print(f'\nTOTAL EXPOSURE: ${total:.2f}')
print(f'MAX ALLOWED: $60.00')
print(f'OVER LIMIT: {"YES" if total > 60 else "NO"}')
