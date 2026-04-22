import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT bracket_title, shares, entry_price, quantity FROM trades WHERE status = 'open'")
positions = cur.fetchall()

print('OPEN POSITIONS ANALYSIS')
print('='*60)

total_cost = 0
total_win_pnl = 0
win_pnls = []
costs = []

for title, shares, price, cost in positions:
    actual_cost = cost if cost else shares * price
    win_payout = shares * 1.0  # Get $1 per share if we win
    win_pnl = win_payout - actual_cost
    
    total_cost += actual_cost
    total_win_pnl += win_pnl
    win_pnls.append(win_pnl)
    costs.append(actual_cost)
    
    print(f'{title[:50]}...')
    print(f'  {shares:.2f} shares @ ${price:.2f} = ${actual_cost:.2f}')
    print(f'  WIN: +${win_pnl:.2f} | LOSE: -${actual_cost:.2f}')

print()
print('='*60)
print('SCENARIO ANALYSIS')
print('='*60)

# Sort by profitability (best wins first, worst losses last)
combined = list(zip(win_pnls, costs))
combined.sort(key=lambda x: x[0], reverse=True)

# Current realized P&L
realized = 1.79

print(f'\nCurrent Realized P&L: ${realized:.2f}')
print(f'Current USDC: $30.70')
print(f'Total Open Cost: ${total_cost:.2f}')
print(f'Total Shares: {sum(shares for _, shares, _, _ in positions):.2f}')
print()

# 75% = 7.5 wins, lets do 7 and 8
n = len(positions)
for wins in [7, 8]:
    losses = n - wins
    # Best case: highest profit wins, lowest cost losses
    best_win_pnl = sum(combined[i][0] for i in range(wins))
    best_loss = sum(combined[-(i+1)][1] for i in range(losses))
    best_net = best_win_pnl - best_loss
    
    # Worst case: lowest profit wins, highest cost losses
    worst_win_pnl = sum(combined[-(losses+1+i)][0] for i in range(wins))
    worst_loss = sum(combined[i][1] for i in range(losses))
    worst_net = worst_win_pnl - worst_loss
    
    # Average case
    avg_win = total_win_pnl / n
    avg_cost = total_cost / n
    avg_net = wins * avg_win - losses * avg_cost
    
    total_pnl = realized + avg_net
    portfolio = 30.70 + sum(combined[i][0] + combined[i][1] for i in range(wins))  # USDC + winning payouts
    
    print(f'{wins} WINS, {losses} LOSSES (75% win rate):')
    print(f'  Expected P&L from open: ${avg_net:.2f}')
    print(f'  Total Realized P&L: ${total_pnl:.2f}')
    print(f'  Est. Final USDC: ${30.70 + avg_net + total_cost:.2f}')
    print()

# All win scenario
print('IF ALL 10 WIN:')
all_win_pnl = total_win_pnl
final_usdc = 30.70 + total_cost + all_win_pnl  # Get back cost + profit
print(f'  P&L from open: +${all_win_pnl:.2f}')
print(f'  Total Realized P&L: ${realized + all_win_pnl:.2f}')
print(f'  Final Portfolio: ${final_usdc:.2f}')
