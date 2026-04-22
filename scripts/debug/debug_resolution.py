# -*- coding: utf-8 -*-
"""Debug resolution API calls."""
import requests
import json
import sqlite3

# Get a market ID from DB
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("SELECT market_id, bracket_title FROM trades LIMIT 5")
trades = cur.fetchall()
conn.close()

print("Checking resolution status for each market:")
print("-" * 70)

for market_id, title in trades:
    title = title.replace('\u00b0', 'deg')[:60]
    print(f"\nMarket: {title}")
    print(f"  ID: {market_id}")
    
    # Try gamma API
    url = f"https://gamma-api.polymarket.com/markets/{market_id}"
    print(f"  URL: {url}")
    
    try:
        resp = requests.get(url, timeout=10)
        print(f"  Status: {resp.status_code}")
        
        if resp.status_code == 200:
            data = resp.json()
            print(f"  Closed: {data.get('closed')}")
            print(f"  Resolution Time: {data.get('resolutionTime')}")
            print(f"  End Date: {data.get('endDate')}")
            print(f"  Outcome Prices: {data.get('outcomePrices')}")
        else:
            print(f"  Response: {resp.text[:200]}")
    except Exception as e:
        print(f"  Error: {e}")
