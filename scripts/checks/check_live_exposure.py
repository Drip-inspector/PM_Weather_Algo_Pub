import sqlite3

conn = sqlite3.connect('data/live_trading.db')

positions = conn.execute("""
    SELECT bracket_title, direction, entry_price, shares, entry_cost_usd
    FROM trades 
    WHERE status = 'open'
    ORDER BY entry_cost_usd DESC NULLS LAST
""").fetchall()

total = 0
print('LIVE OPEN POSITIONS:')
print('='*70)
for p in positions:
    title, direction, price, shares, cost = p
    cost = cost if cost else (price * (shares or 0))
    total += cost
    print(f'{title[:55]}')
    print(f'  {direction} @ ${price:.2f} | Cost: ${cost:.2f}')
    print()

print('='*70)
print(f'TOTAL LIVE EXPOSURE: ${total:.2f}')
print(f'LIMIT: $40')
if total > 40:
    print(f'⚠️ OVER LIMIT BY: ${total - 40:.2f}')
else:
    print('✅ Within limit')
conn.close()
