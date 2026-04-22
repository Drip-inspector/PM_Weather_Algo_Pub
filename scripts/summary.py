import sqlite3
conn = sqlite3.connect('data/paper_trading.db')
c = conn.cursor()

# Get closed trades summary
c.execute('SELECT COUNT(*), SUM(realized_pnl), SUM(entry_cost_usd) FROM trades WHERE status = "closed"')
closed_count, total_pnl, total_closed_cost = c.fetchone()

# Get open trades summary  
c.execute('SELECT COUNT(*), SUM(entry_cost_usd) FROM trades WHERE status = "open"')
open_count, total_open_cost = c.fetchone()

# Get win/loss counts
c.execute('SELECT COUNT(*) FROM trades WHERE status = "closed" AND realized_pnl > 0')
wins = c.fetchone()[0]
c.execute('SELECT COUNT(*) FROM trades WHERE status = "closed" AND realized_pnl <= 0')
losses = c.fetchone()[0]

print(f'=== PAPER TRADING SUMMARY ===')
print(f'Open positions: {open_count or 0}')
print(f'Open exposure: ${(total_open_cost or 0):.2f}')
print(f'')
print(f'Closed trades: {closed_count or 0}')
print(f'Wins: {wins or 0} | Losses: {losses or 0}')
win_rate = (wins/(wins+losses)*100) if (wins and losses and (wins+losses) > 0) else 0
print(f'Win rate: {win_rate:.1f}%')
print(f'')
print(f'Realized P&L: ${(total_pnl or 0):.2f}')

conn.close()
