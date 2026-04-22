#!/usr/bin/env python3
"""Check on-chain data for accurate P&L using Polymarket API."""
import os
import requests
from dotenv import load_dotenv
load_dotenv()

# Wallet address  
WALLET = os.getenv('POLY_FUNDER_ADDRESS')
if not WALLET:
    raise ValueError("Set POLY_FUNDER_ADDRESS environment variable")
print(f"Wallet: {WALLET}")

# Polygonscan API for USDC balance
print("\n=== WALLET BALANCES ===")
POLYGONSCAN_API = os.getenv('POLYGONSCAN_API_KEY', '')
USDC_CONTRACT = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"

try:
    # Get USDC balance via Polygonscan
    resp = requests.get(
        "https://api.polygonscan.com/api",
        params={
            "module": "account",
            "action": "tokenbalance",
            "contractaddress": USDC_CONTRACT,
            "address": WALLET,
            "tag": "latest",
            "apikey": POLYGONSCAN_API
        },
        timeout=30
    )
    if resp.status_code == 200:
        data = resp.json()
        if data.get('status') == '1':
            usdc_raw = int(data.get('result', 0))
            usdc_balance = usdc_raw / 1e6
            print(f"USDC Balance: ${usdc_balance:.2f}")
        else:
            print(f"Polygonscan: {data.get('message')}")
except Exception as e:
    print(f"USDC balance error: {e}")

# Check Polymarket gamma API for positions
print("\n=== OPEN POSITIONS (Gamma API) ===")
try:
    resp = requests.get(
        "https://gamma-api.polymarket.com/positions",
        params={"user": WALLET},
        timeout=30
    )
    if resp.status_code == 200:
        positions = resp.json()
        total_value = 0
        for pos in positions:
            outcome = pos.get('outcome', '')
            market = pos.get('market', {})
            question = market.get('question', pos.get('title', 'Unknown'))[:55]
            size = float(pos.get('size', 0))
            avg_price = float(pos.get('avgPrice', 0))
            cur_price = float(pos.get('currentPrice', pos.get('price', 0)))
            
            if size > 0.01:
                value = size * cur_price
                cost = size * avg_price
                unrealized = value - cost
                total_value += value
                print(f"\n  {question}...")
                print(f"    {outcome}: {size:.2f} shares @ avg ${avg_price:.3f}")
                print(f"    Current: ${cur_price:.3f} | Value: ${value:.2f} | Unrealized: ${unrealized:+.2f}")
        
        print(f"\n=== TOTAL POSITION VALUE: ${total_value:.2f} ===")
    else:
        print(f"Gamma API: {resp.status_code} - {resp.text[:200]}")
except Exception as e:
    print(f"Positions error: {e}")

# Try to get trade history
print("\n=== TRADE HISTORY (CLOB) ===")
try:
    resp = requests.get(
        "https://clob.polymarket.com/trades",
        params={"maker": WALLET},
        headers={"Accept": "application/json"},
        timeout=30
    )
    if resp.status_code == 200:
        trades = resp.json()
        if isinstance(trades, list):
            print(f"Found {len(trades)} trades as maker")
            for t in trades[:5]:
                print(f"  {t}")
    else:
        print(f"CLOB trades: {resp.status_code}")
except Exception as e:
    print(f"Trades error: {e}")

# Try taker trades
try:
    resp = requests.get(
        "https://clob.polymarket.com/trades",
        params={"taker": WALLET},
        headers={"Accept": "application/json"},
        timeout=30
    )
    if resp.status_code == 200:
        trades = resp.json()
        if isinstance(trades, list):
            print(f"Found {len(trades)} trades as taker")
except Exception as e:
    pass

# Check data-api for profile
print("\n=== PROFILE (Data API) ===")
try:
    resp = requests.get(
        f"https://data-api.polymarket.com/profile/{WALLET}",
        timeout=30
    )
    if resp.status_code == 200:
        data = resp.json()
        for key, val in data.items():
            if 'pnl' in key.lower() or 'balance' in key.lower() or 'value' in key.lower():
                print(f"  {key}: {val}")
    else:
        print(f"Profile: {resp.status_code}")
except Exception as e:
    print(f"Profile error: {e}")
