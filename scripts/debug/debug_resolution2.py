# -*- coding: utf-8 -*-
"""Debug resolution - search for closed weather markets."""
import requests
import json
import sqlite3

# Search for closed weather markets
print("Searching for closed weather markets...")
print("-" * 70)

url = "https://gamma-api.polymarket.com/markets"
params = {
    "closed": "true",
    "tag": "Weather",
    "limit": 50,
}

resp = requests.get(url, params=params, timeout=30)
print(f"Status: {resp.status_code}")

if resp.status_code == 200:
    markets = resp.json()
    print(f"Found {len(markets)} closed weather markets")
    
    for m in markets[:10]:
        q = m.get("question", "")
        cond_id = m.get("conditionId", "N/A")
        market_id = m.get("id", "N/A")
        prices = m.get("outcomePrices", "[]")
        res_time = m.get("resolutionTime")
        
        # Check if it's a Feb 12 or Feb 13 market
        if "February 12" in q or "February 13" in q:
            print(f"\n{q}")
            print(f"  Market ID: {market_id}")
            print(f"  Condition ID: {cond_id}")
            print(f"  Prices: {prices}")
            print(f"  Resolution Time: {res_time}")

# Also search by condition ID from our trades
print("\n" + "=" * 70)
print("Checking our stored condition IDs...")
print("-" * 70)

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT bracket_id, bracket_title, clob_token_id FROM trades")
trades = cur.fetchall()
conn.close()

# Try searching by token ID
for bracket_id, title, token_id in trades[:3]:
    print(f"\nTitle: {title[:60].replace(chr(176), 'deg')}")
    print(f"  Bracket ID: {bracket_id}")
    print(f"  Token ID: {token_id[:40] if token_id else 'None'}...")
    
    # Try CLOB API to get market info via token
    if token_id:
        clob_url = f"https://clob.polymarket.com/markets/{token_id}"
        try:
            resp = requests.get(clob_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                print(f"  CLOB Status: {resp.status_code}")
                print(f"  Market data: {json.dumps(data)[:200]}...")
            else:
                print(f"  CLOB: {resp.status_code}")
        except Exception as e:
            print(f"  CLOB error: {e}")
