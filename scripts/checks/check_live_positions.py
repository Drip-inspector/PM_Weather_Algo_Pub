import sqlite3
conn = sqlite3.connect('data/live_trading.db')
c = conn.cursor()
c.execute("SELECT bracket_title, direction, shares, entry_price, status FROM trades WHERE status='open'")
rows = c.fetchall()
print(f'LIVE POSITIONS ({len(rows)}):')
total_exp = 0
for r in rows:
    cost = r[2] * r[3] if r[2] and r[3] else 0
    total_exp += cost
    print(f'  {r[1]} | {r[0][:60]}')
    print(f'    {r[2]:.2f} shares @ ${r[3]:.2f} = ${cost:.2f}')
print(f'\nTotal exposure: ${total_exp:.2f}')
conn.close()
