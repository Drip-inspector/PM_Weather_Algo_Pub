#!/usr/bin/env python3
"""Get on-chain token balances using py-clob-client."""
import os
import sqlite3
from dotenv import load_dotenv
load_dotenv()

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds

# Config
CLOB_HOST = os.getenv("CLOB_HOST", "https://clob.polymarket.com")
CHAIN_ID = 137  # Polygon

# Credentials
api_key = os.getenv("CLOB_API_KEY")
api_secret = os.getenv("CLOB_API_SECRET")
api_passphrase = os.getenv("CLOB_API_PASSPHRASE")
funder = os.getenv("POLY_FUNDER_ADDRESS")
private_key = os.getenv("POLY_PRIVATE_KEY")

print(f"Wallet: {funder}")
print(f"API Key: {api_key[:10]}..." if api_key else "No API key")

# Initialize client
creds = ApiCreds(
    api_key=api_key,
    api_secret=api_secret,
    api_passphrase=api_passphrase
)

client = ClobClient(
    host=CLOB_HOST,
    chain_id=CHAIN_ID,
    key=private_key,
    creds=creds,
    signature_type=2,  # GNOSIS_SAFE
    funder=funder
)

print("Client initialized\n")

# Get token IDs from our trades
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("""
    SELECT bracket_id, bracket_title, direction, shares, entry_price, 
           status, realized_pnl, clob_token_id, yes_token_id, no_token_id
    FROM trades 
    ORDER BY timestamp DESC
""")
trades = cur.fetchall()

print(f"=== CHECKING {len(trades)} TRADES ===\n")

total_onchain = 0
total_realized = 0
open_positions = []
closed_positions = []

for trade in trades:
    bracket_id, title, direction, db_shares, entry_price, status, pnl, clob_token, yes_token, no_token = trade
    
    # Get the right token based on direction
    if direction == 'BUY_NO':
        token_id = clob_token or no_token
    else:
        token_id = clob_token or yes_token
    
    if not token_id:
        continue
    
    # Query on-chain balance
    try:
        balance_raw = client.get_balance(token_id)
        onchain = float(balance_raw) if balance_raw else 0
    except Exception as e:
        onchain = 0
    
    title_short = title[:50] if title else "Unknown"
    
    if onchain > 0.01:
        # Still holding
        value = onchain * 1.0  # Value if it resolves in our favor
        cost = onchain * entry_price
        unrealized = value - cost
        total_onchain += value
        open_positions.append({
            'title': title_short,
            'shares': onchain,
            'entry': entry_price,
            'value': value,
            'unrealized': unrealized
        })
    elif status in ('redeemed', 'closed', 'resolved_lost') and pnl is not None:
        total_realized += pnl
        closed_positions.append({
            'title': title_short,
            'pnl': pnl,
            'status': status
        })

conn.close()

# Print results
print("=== OPEN POSITIONS (On-Chain) ===")
for p in open_positions:
    print(f"  {p['title']}...")
    print(f"    {p['shares']:.2f} shares @ ${p['entry']:.2f} | Value: ${p['value']:.2f} | Unrealized: ${p['unrealized']:+.2f}")

print(f"\n=== CLOSED POSITIONS ===")
for p in closed_positions:
    sign = '+' if p['pnl'] > 0 else ''
    result = 'WIN' if p['pnl'] > 0 else 'LOSS'
    print(f"  [{result}] {p['title']}... {sign}${p['pnl']:.2f}")

print(f"\n{'='*60}")
print(f"OPEN POSITION VALUE: ${total_onchain:.2f}")
print(f"REALIZED P&L: ${total_realized:.2f}")
print(f"TOTAL: ${total_onchain + total_realized:.2f}")
print(f"{'='*60}")
