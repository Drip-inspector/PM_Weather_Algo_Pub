"""Check closed trade outcomes."""
import sqlite3
conn = sqlite3.connect('data/paper_trading.db')
cur = conn.cursor()
cur.execute('SELECT bracket_title, direction, entry_price, exit_price, realized_pnl, status FROM trades WHERE status="closed" ORDER BY exit_time DESC')
print('Closed Trades:')
wins = 0
losses = 0
for row in cur.fetchall():
    pnl = row[4] if row[4] else 0
    status = 'WIN' if pnl >= 0 else 'LOSS'
    if pnl >= 0:
        wins += 1
    else:
        losses += 1
    print(f'{status:4} | ${pnl:+7.2f} | {row[0][:55]}')
print(f'\nTotal: {wins} wins, {losses} losses = {wins/(wins+losses)*100:.0f}% win rate')
conn.close()
