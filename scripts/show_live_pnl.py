import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

cur.execute("SELECT bracket_title, quantity, entry_price FROM trades WHERE status='open'")
rows = cur.fetchall()

print('=== LIVE TRADING DB ===')
total = 0
for r in rows:
    print(f'{r[0][:45]}: cost ${r[1]:.2f}')
    total += r[1]

print(f'---')
print(f'Total Exposure: ${total:.2f}')
print(f'Positions: {len(rows)}')
