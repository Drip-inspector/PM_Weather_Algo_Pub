"""Check current Seoul market status and prices."""
import requests
import json

# Our Seoul position is market 204914
market_id = "204914"

print("=== CHECKING SEOUL MARKET STATUS ===")
print()

# Try CLOB API
try:
    r = requests.get(f'https://clob.polymarket.com/markets/{market_id}')
    if r.status_code == 200:
        data = r.json()
        print(f"Market ID: {market_id}")
        print(f"Question: {data.get('question', 'N/A')}")
        print(f"Active: {data.get('active')}")
        print(f"Closed: {data.get('closed')}")
        print(f"End date: {data.get('end_date_iso')}")
        if data.get('tokens'):
            print(f"Tokens: {json.dumps(data['tokens'], indent=2)}")
    elif r.status_code == 404:
        print(f"Market {market_id} not found (404) - likely resolved")
    else:
        print(f"CLOB API returned status {r.status_code}")
except Exception as e:
    print(f"CLOB API error: {e}")

# Also try gamma
print()
print("--- Gamma API ---")
try:
    r = requests.get(f'https://gamma-api.polymarket.com/markets/{market_id}')
    if r.status_code == 200:
        data = r.json()
        print(f"Question: {data.get('question', 'N/A')}")
        print(f"Resolution: {data.get('resolution', 'N/A')}")
        print(f"End date: {data.get('endDate', 'N/A')}")
    elif r.status_code == 404:
        print(f"Market {market_id} not found on gamma")
    else:
        print(f"Gamma API returned status {r.status_code}")
except Exception as e:
    print(f"Gamma API error: {e}")

# Check market book for current prices
print()
print("--- Order Book ---")
try:
    # Get the NO token price
    no_token = "32527103615201149291480207150096995448348937705501224615278033963841036324770"
    r = requests.get(f'https://clob.polymarket.com/book?token_id={no_token}')
    if r.status_code == 200:
        data = r.json()
        if data.get('asks'):
            best_ask = data['asks'][0] if data['asks'] else None
            print(f"NO best ask: {best_ask}")
        if data.get('bids'):
            best_bid = data['bids'][0] if data['bids'] else None
            print(f"NO best bid: {best_bid}")
    else:
        print(f"Order book returned status {r.status_code}")
except Exception as e:
    print(f"Order book error: {e}")
