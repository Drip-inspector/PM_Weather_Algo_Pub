# -*- coding: utf-8 -*-
"""Get Toronto market prices directly from CLOB."""
import requests
import json
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Get all weather markets
url = 'https://gamma-api.polymarket.com/markets?closed=false&limit=200'
resp = requests.get(url)
markets = resp.json()

print("Toronto Feb 13 Markets:")
print("-" * 80)

for m in markets:
    q = m.get('question', '')
    if 'Toronto' in q and 'February 13' in q:
        cond_id = m.get('conditionId', 'N/A')
        outcomes = m.get('outcomes', '[]')
        prices = m.get('outcomePrices', '[]')
        
        try:
            outcomes = json.loads(outcomes) if isinstance(outcomes, str) else outcomes
            prices = json.loads(prices) if isinstance(prices, str) else prices
        except:
            pass
        
        print(f"Q: {q}")
        print(f"   Outcomes: {outcomes}")
        print(f"   Prices: {prices}")
        print(f"   Condition ID: {cond_id}")
        print()

# Also check CLOB directly
print("\n" + "=" * 80)
print("Checking CLOB API directly...")
clob_url = "https://clob.polymarket.com/markets"
try:
    resp = requests.get(clob_url, params={"limit": 200})
    data = resp.json()
    for m in data.get('data', []):
        q = m.get('question', '')
        if 'Toronto' in q and 'February 13' in q:
            print(f"CLOB: {q}")
            print(f"   Token IDs: {m.get('clobTokenIds', 'N/A')}")
            print()
except Exception as e:
    print(f"CLOB error: {e}")
