"""Analyze win rate on resolved weather positions."""
import os
from dotenv import load_dotenv
from collections import defaultdict
load_dotenv()

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds

pk = os.getenv('POLYGON_PRIVATE_KEY')
host = os.getenv('CLOB_HOST', 'https://clob.polymarket.com')
api_key = os.getenv('CLOB_API_KEY')
api_secret = os.getenv('CLOB_API_SECRET')
api_passphrase = os.getenv('CLOB_API_PASSPHRASE')
sig_type = int(os.getenv('POLY_SIGNATURE_TYPE', '0'))
funder = os.getenv('POLY_FUNDER_ADDRESS')

client = ClobClient(host=host, key=pk, chain_id=137, signature_type=sig_type, funder=funder)
creds = ApiCreds(api_key=api_key, api_secret=api_secret, api_passphrase=api_passphrase)
client.set_api_creds(creds)

# Get all trades
trades = client.get_trades()
print(f'Total trades: {len(trades)}')

# Group by market (condition_id)
markets = defaultdict(list)
for t in trades:
    markets[t['market']].append(t)

print(f'Unique markets: {len(markets)}')

# Check each market for resolution
wins = []
losses = []
open_positions = []

for condition_id, market_trades in markets.items():
    try:
        market_info = client.get_market(condition_id)
        if not market_info:
            continue
            
        question = market_info.get('question', 'Unknown')
        is_closed = market_info.get('closed', False)
        tokens = market_info.get('tokens', [])
        
        # Calculate our position
        position = defaultdict(lambda: {'shares': 0, 'cost': 0})
        for t in market_trades:
            asset_id = t['asset_id']
            side = t['side']
            size = float(t['size'])
            price = float(t['price'])
            outcome = t['outcome']
            
            if side == 'BUY':
                position[asset_id]['shares'] += size
                position[asset_id]['cost'] += size * price
                position[asset_id]['outcome'] = outcome
            elif side == 'SELL':
                position[asset_id]['shares'] -= size
                position[asset_id]['cost'] -= size * price
        
        # Check if we have any position
        for asset_id, pos in position.items():
            if pos['shares'] < 0.01:
                continue
                
            # Find if this token won
            token_won = None
            for token in tokens:
                if token.get('token_id') == asset_id:
                    token_won = token.get('winner', False)
                    break
            
            entry_price = pos['cost'] / pos['shares'] if pos['shares'] > 0 else 0
            
            if is_closed:
                if token_won:
                    pnl = pos['shares'] * 1.0 - pos['cost']
                    wins.append({
                        'market': question[:60],
                        'outcome': pos['outcome'],
                        'shares': pos['shares'],
                        'entry': entry_price,
                        'pnl': pnl
                    })
                else:
                    pnl = 0 - pos['cost']
                    losses.append({
                        'market': question[:60],
                        'outcome': pos['outcome'],
                        'shares': pos['shares'],
                        'entry': entry_price,
                        'pnl': pnl
                    })
            else:
                open_positions.append({
                    'market': question[:60],
                    'outcome': pos['outcome'],
                    'shares': pos['shares'],
                    'entry': entry_price
                })
    except Exception as e:
        pass

print(f'\n=== RESOLVED POSITIONS ===')
print(f'Wins: {len(wins)}')
print(f'Losses: {len(losses)}')
total_resolved = len(wins) + len(losses)
win_rate = len(wins) / total_resolved * 100 if total_resolved > 0 else 0
print(f'Win Rate: {win_rate:.1f}%')

total_win_pnl = sum(w['pnl'] for w in wins)
total_loss_pnl = sum(l['pnl'] for l in losses)
print(f'\nWin P&L: +${total_win_pnl:.2f}')
print(f'Loss P&L: ${total_loss_pnl:.2f}')
print(f'Net Resolved P&L: ${total_win_pnl + total_loss_pnl:.2f}')

print(f'\n--- WINS ({len(wins)}) ---')
for w in wins:
    print(f"  {w['outcome']}: {w['market'][:45]}... | Entry ${w['entry']:.2f} | P&L +${w['pnl']:.2f}")

print(f'\n--- LOSSES ({len(losses)}) ---')
for l in losses:
    print(f"  {l['outcome']}: {l['market'][:45]}... | Entry ${l['entry']:.2f} | P&L ${l['pnl']:.2f}")

print(f'\nOpen positions: {len(open_positions)}')
