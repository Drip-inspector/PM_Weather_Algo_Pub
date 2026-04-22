"""Check exposure calculation bug."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')

print('Open trades - quantity vs entry_cost_usd:')
for row in conn.execute("SELECT bracket_title, quantity, entry_cost_usd, shares FROM trades WHERE status = 'open'"):
    bracket = row[0][:50] if row[0] else 'N/A'
    qty = row[1] or 0
    cost = row[2] or 0
    shares = row[3] or 0
    print(f'  {bracket}: qty=${qty:.2f}, cost=${cost:.2f}, shares={shares:.2f}')

total_qty = conn.execute("SELECT SUM(quantity) FROM trades WHERE status = 'open'").fetchone()[0] or 0
total_cost = conn.execute("SELECT SUM(entry_cost_usd) FROM trades WHERE status = 'open'").fetchone()[0] or 0

print()
print(f'Total by quantity (WHAT BOT USES): ${total_qty:.2f}')
print(f'Total by entry_cost_usd (CORRECT): ${total_cost:.2f}')
print()
print(f'DISCREPANCY: ${abs(total_qty - total_cost):.2f}')
