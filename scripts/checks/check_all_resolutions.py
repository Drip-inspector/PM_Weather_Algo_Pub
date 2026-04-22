"""Check all resolved trades and their P&L."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("=== ALL NON-OPEN TRADES ===\n")

cur.execute('''
    SELECT bracket_title, status, realized_pnl, shares, entry_price, exit_time
    FROM trades 
    WHERE status != 'open'
    ORDER BY exit_time DESC
''')

total_wins = 0
total_losses = 0
total_pnl = 0

for row in cur.fetchall():
    title, status, pnl, shares, entry, exit_time = row
    pnl = pnl or 0
    total_pnl += pnl
    
    if pnl > 0:
        total_wins += 1
        marker = "[WIN]"
    elif pnl < 0:
        total_losses += 1
        marker = "[LOSS]"
    else:
        marker = "[---]"
    
    print(f"{marker} | ${pnl:+.2f} | {title[:50]}...")
    print(f"      Status: {status} | Shares: {shares or 0:.1f} | Entry: ${entry or 0:.2f}")
    print()

print("=" * 60)
print(f"WINS: {total_wins} | LOSSES: {total_losses} | TOTAL P&L: ${total_pnl:.2f}")
print(f"Win Rate: {total_wins}/{total_wins + total_losses} = {100*total_wins/(total_wins+total_losses) if total_wins+total_losses > 0 else 0:.1f}%")

conn.close()
