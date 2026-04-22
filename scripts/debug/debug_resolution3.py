# -*- coding: utf-8 -*-
"""Debug resolution - match by title."""
import requests
import json
import sqlite3

# Get our trade titles
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT trade_id, bracket_title, shares, entry_price, direction FROM trades")
our_trades = cur.fetchall()
conn.close()

print("Our positions:")
for trade_id, title, shares, price, direction in our_trades:
    title_clean = title.replace('\u00b0', 'deg')
    print(f"  {title_clean[:50]}... | {shares:.2f} shares")

# Search for ALL closed weather markets 
print("\n" + "=" * 70)
print("Searching for closed weather markets (all)...")

all_closed = []
offset = 0
while True:
    url = "https://gamma-api.polymarket.com/markets"
    params = {
        "closed": "true",
        "tag": "Weather",
        "limit": 100,
        "offset": offset,
    }
    resp = requests.get(url, params=params, timeout=30)
    if resp.status_code != 200:
        break
    markets = resp.json()
    if not markets:
        break
    all_closed.extend(markets)
    offset += 100
    if len(markets) < 100:
        break

print(f"Found {len(all_closed)} closed weather markets total")

# Find matches for our trades
print("\n" + "=" * 70)
print("Matching our trades to closed markets...")

for trade_id, title, shares, price, direction in our_trades:
    title_clean = title.replace('\u00b0', 'deg')
    print(f"\n{title_clean[:60]}...")
    
    # Find matching closed market
    found = False
    for m in all_closed:
        q = m.get("question", "")
        # Normalize both for comparison
        q_norm = q.replace('\u00b0', 'deg').lower()
        title_norm = title.replace('\u00b0', 'deg').lower()
        
        if title_norm == q_norm or title.lower() == q.lower():
            found = True
            prices = m.get("outcomePrices", "[]")
            if isinstance(prices, str):
                prices = json.loads(prices)
            
            yes_price = float(prices[0]) if len(prices) > 0 else 0
            no_price = float(prices[1]) if len(prices) > 1 else 0
            
            print(f"  MATCHED - Market ID: {m.get('id')}")
            print(f"  Resolution: YES={yes_price:.2f}, NO={no_price:.2f}")
            
            # Determine win/loss
            if "NO" in direction:
                won = no_price > 0.5
            else:
                won = yes_price > 0.5
            
            payout = shares * 1.0 if won else 0
            entry_cost = shares * price
            pnl = payout - entry_cost
            
            if won:
                print(f"  RESULT: WON! Payout: ${payout:.2f}, P&L: ${pnl:+.2f}")
            else:
                print(f"  RESULT: LOST. P&L: ${pnl:+.2f}")
            break
    
    if not found:
        print(f"  NOT RESOLVED (market still open)")
