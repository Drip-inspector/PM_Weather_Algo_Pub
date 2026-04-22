"""Analyze actual P&L from live trades database."""

import sqlite3
from pathlib import Path

db_path = Path('data/live_trading.db')
conn = sqlite3.connect(db_path)

# Get all trades with P&L info
query = '''
SELECT 
    trade_id,
    bracket_title,
    direction,
    entry_price,
    entry_cost_usd,
    shares,
    status,
    realized_pnl,
    timestamp
FROM trades 
ORDER BY timestamp
'''

print('=== ALL TRADES ===')
print()

wins = []
losses = []
stop_losses = []
open_trades = []

for row in conn.execute(query):
    trade_id, bracket, direction, entry_price, cost, shares, status, pnl, ts = row
    
    short_bracket = bracket[:50] if bracket else "N/A"
    pnl = pnl or 0
    cost = cost or 0
    
    # Categorize
    if status == 'open':
        open_trades.append((short_bracket, cost, pnl))
        outcome = "OPEN"
    elif 'stop' in status.lower():
        stop_losses.append((short_bracket, cost, pnl))
        outcome = "STOP-LOSS"
    elif pnl > 0:
        wins.append((short_bracket, cost, pnl))
        outcome = "WIN"
    elif pnl < 0:
        losses.append((short_bracket, cost, pnl))
        outcome = "LOSS"
    else:
        outcome = "BREAK-EVEN"
    
    print(f'{outcome:10s} | ${pnl:+6.2f} | ${cost:5.2f} cost | {short_bracket}')

print()
print('=' * 70)
print('SUMMARY')
print('=' * 70)
print()

# Calculate stats
total_wins = len(wins)
total_losses = len(losses)
total_stops = len(stop_losses)
total_open = len(open_trades)
total_resolved = total_wins + total_losses + total_stops

print(f'Resolved trades: {total_resolved}')
print(f'  - Wins: {total_wins}')
print(f'  - Losses: {total_losses}')
print(f'  - Stop-losses: {total_stops}')
print(f'Open trades: {total_open}')
print()

if wins:
    avg_win = sum(w[2] for w in wins) / len(wins)
    avg_win_cost = sum(w[1] for w in wins) / len(wins)
    print(f'Average WIN: ${avg_win:.2f} profit on ${avg_win_cost:.2f} cost ({avg_win/avg_win_cost*100:.1f}% return)')
    
if losses:
    avg_loss = sum(l[2] for l in losses) / len(losses)
    avg_loss_cost = sum(l[1] for l in losses) / len(losses)
    print(f'Average LOSS: ${avg_loss:.2f} loss on ${avg_loss_cost:.2f} cost ({avg_loss/avg_loss_cost*100:.1f}% return)')

if stop_losses:
    avg_stop = sum(s[2] for s in stop_losses) / len(stop_losses)
    avg_stop_cost = sum(s[1] for s in stop_losses) / len(stop_losses)
    print(f'Average STOP-LOSS: ${avg_stop:.2f} loss on ${avg_stop_cost:.2f} cost ({avg_stop/avg_stop_cost*100:.1f}% return)')

print()
total_pnl = sum(w[2] for w in wins) + sum(l[2] for l in losses) + sum(s[2] for s in stop_losses)
print(f'Total realized P&L: ${total_pnl:.2f}')

if total_resolved > 0:
    win_rate = total_wins / total_resolved * 100
    print(f'Win rate: {total_wins}/{total_resolved} = {win_rate:.1f}%')

# Show breakdown by city
print()
print('=== BY CITY ===')
all_trades = wins + losses + stop_losses

city_stats = {}
for bracket, cost, pnl in all_trades:
    # Extract city from bracket title
    if 'London' in bracket:
        city = 'London'
    elif 'Toronto' in bracket:
        city = 'Toronto'
    elif 'Dallas' in bracket:
        city = 'Dallas'
    elif 'Seoul' in bracket:
        city = 'Seoul'
    elif 'Miami' in bracket:
        city = 'Miami'
    elif 'Seattle' in bracket:
        city = 'Seattle'
    elif 'Chicago' in bracket:
        city = 'Chicago'
    elif 'Atlanta' in bracket:
        city = 'Atlanta'
    elif 'New York' in bracket:
        city = 'NYC'
    else:
        city = 'Other'
    
    if city not in city_stats:
        city_stats[city] = {'wins': 0, 'losses': 0, 'pnl': 0, 'cost': 0}
    
    city_stats[city]['cost'] += cost
    city_stats[city]['pnl'] += pnl
    if pnl > 0:
        city_stats[city]['wins'] += 1
    else:
        city_stats[city]['losses'] += 1

for city, stats in sorted(city_stats.items(), key=lambda x: x[1]['pnl'], reverse=True):
    total = stats['wins'] + stats['losses']
    wr = stats['wins'] / total * 100 if total > 0 else 0
    print(f'{city:10s}: {stats["wins"]}W/{stats["losses"]}L ({wr:.0f}% WR) | P&L: ${stats["pnl"]:+.2f} | Cost: ${stats["cost"]:.2f}')

conn.close()
