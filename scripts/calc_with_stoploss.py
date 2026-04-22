import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT bracket_title, shares, entry_price, quantity FROM trades WHERE status = 'open'")
positions = cur.fetchall()

print('SCENARIO WITH STOP-LOSS EXITS')
print('='*60)

# The NYC 42-43F stop-loss example:
# - Entry: 6.66 shares @ $0.75 = $5.00 cost
# - Exit: sold at ~$0.68 = $4.53 return
# - Loss: -$0.47 (vs -$5.00 if held to resolution and lost)
# Stop-loss typically exits at ~90% of cost (loses ~10% vs 100%)

STOPLOSS_RECOVERY = 0.90  # Get back 90% of cost on stop-loss exit

total_cost = 0
total_win_pnl = 0
win_pnls = []
costs = []

for title, shares, price, cost in positions:
    actual_cost = cost if cost else shares * price
    win_payout = shares * 1.0
    win_pnl = win_payout - actual_cost
    
    total_cost += actual_cost
    total_win_pnl += win_pnl
    win_pnls.append(win_pnl)
    costs.append(actual_cost)

n = len(positions)
avg_win = total_win_pnl / n
avg_cost = total_cost / n
avg_stoploss_loss = avg_cost * (1 - STOPLOSS_RECOVERY)  # ~$0.50 loss per position

print(f'Positions: {n}')
print(f'Total Cost: ${total_cost:.2f}')
print(f'Avg Win Profit: +${avg_win:.2f}')
print(f'Avg Full Loss: -${avg_cost:.2f}')
print(f'Avg Stop-Loss Exit: -${avg_stoploss_loss:.2f} (recover {STOPLOSS_RECOVERY*100:.0f}%)')
print()
print('Current Realized P&L: $1.79')
print('Current USDC: $30.70')
print()
print('='*60)
print('WITHOUT STOP-LOSS (full losses)')
print('='*60)

for wins in [7, 8]:
    losses = n - wins
    net = wins * avg_win - losses * avg_cost
    total_pnl = 1.79 + net
    final = 30.70 + total_cost + net
    print(f'{wins}W/{losses}L: Open P&L ${net:+.2f} | Total P&L ${total_pnl:+.2f} | Portfolio ${final:.2f}')

print()
print('='*60)
print('WITH STOP-LOSS (losses capped at ~10%)')
print('='*60)

for wins in [7, 8]:
    losses = n - wins
    net = wins * avg_win - losses * avg_stoploss_loss
    total_pnl = 1.79 + net
    final = 30.70 + total_cost + net
    print(f'{wins}W/{losses}L: Open P&L ${net:+.2f} | Total P&L ${total_pnl:+.2f} | Portfolio ${final:.2f}')

print()
print('='*60)
print('COMPARISON')
print('='*60)
print()
print('At 75% win rate (7W/3L):')
no_sl = 7 * avg_win - 3 * avg_cost
with_sl = 7 * avg_win - 3 * avg_stoploss_loss
print(f'  Without stop-loss: ${no_sl:+.2f}')
print(f'  With stop-loss:    ${with_sl:+.2f}')
print(f'  Improvement:       ${with_sl - no_sl:+.2f}')
print()
print('At 80% win rate (8W/2L):')
no_sl = 8 * avg_win - 2 * avg_cost
with_sl = 8 * avg_win - 2 * avg_stoploss_loss
print(f'  Without stop-loss: ${no_sl:+.2f}')
print(f'  With stop-loss:    ${with_sl:+.2f}')
print(f'  Improvement:       ${with_sl - no_sl:+.2f}')
print()
print('BREAK-EVEN WIN RATES:')
print(f'  Without stop-loss: {avg_cost / (avg_win + avg_cost) * 100:.1f}%')
print(f'  With stop-loss:    {avg_stoploss_loss / (avg_win + avg_stoploss_loss) * 100:.1f}%')
