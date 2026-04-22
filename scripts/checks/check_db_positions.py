import sqlite3
conn = sqlite3.connect('data/live_trading.db')
rows = conn.execute("SELECT bracket_title, entry_price, shares, entry_cost_usd FROM trades WHERE status='open'").fetchall()
print(f'DB has {len(rows)} open positions:')
total = 0
for title, price, shares, cost in rows:
    calc_cost = (price or 0) * (shares or 0)
    actual_cost = cost if cost else calc_cost
    total += actual_cost
    print(f'  {title[:50]}')
    print(f'    price={price}, shares={shares}, stored_cost={cost}, calc_cost={calc_cost:.2f}')
print(f'\nTotal calculated exposure: ${total:.2f}')
conn.close()
