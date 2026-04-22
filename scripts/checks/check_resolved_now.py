# -*- coding: utf-8 -*-
"""Check resolution status by querying CLOB for token prices."""
import requests
import json
import sqlite3

# Get our trade titles and token IDs
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("""
    SELECT trade_id, bracket_title, shares, entry_price, direction, 
           clob_token_id, yes_token_id, no_token_id
    FROM trades
""")
our_trades = cur.fetchall()
conn.close()

print("=" * 70)
print("CHECKING POSITION RESOLUTION STATUS")
print("=" * 70)

for trade in our_trades:
    trade_id, title, shares, price, direction, token, yes_tok, no_tok = trade
    title_clean = (title or "Unknown").replace('\u00b0', 'deg')
    shares = shares or 0
    price = price or 0
    
    print(f"\n{title_clean[:60]}...")
    print(f"  Direction: {direction} | Shares: {shares:.2f} | Entry: ${price:.4f}")
    
    # Skip if no shares
    if shares < 0.01:
        print(f"  Status: Shares = 0 (likely already redeemed)")
        continue
    
    # Check CLOB for current prices
    if token:
        try:
            url = f"https://clob.polymarket.com/book?token_id={token}"
            resp = requests.get(url, timeout=10)
            
            if resp.status_code == 200:
                book = resp.json()
                # If there's no order book, market may be resolved
                bids = book.get("bids", [])
                asks = book.get("asks", [])
                
                if not bids and not asks:
                    print(f"  Order book: EMPTY (market likely resolved)")
                else:
                    # Get best bid/ask
                    best_bid = max(float(b.get("price", 0)) for b in bids) if bids else 0
                    best_ask = min(float(a.get("price", 0)) for a in asks) if asks else 1
                    print(f"  Order book: bid=${best_bid:.2f}, ask=${best_ask:.2f}")
                    
                    # Check if price is near 0 or 1 (resolved)
                    if best_bid > 0.95 or best_ask < 0.05:
                        print(f"  LIKELY RESOLVED (extreme prices)")
                    else:
                        print(f"  Status: ACTIVE")
            else:
                print(f"  CLOB error: {resp.status_code}")
        except Exception as e:
            print(f"  Error: {e}")
    else:
        print(f"  No token ID stored")

# Check for Feb 12 markets specifically
print("\n" + "=" * 70)
print("CHECKING FEB 12 MARKETS (should be resolved)")
print("=" * 70)

# Search gamma for Feb 12 resolved
url = "https://gamma-api.polymarket.com/markets"
params = {"closed": "true", "limit": 100}
resp = requests.get(url, params=params, timeout=30)

if resp.status_code == 200:
    markets = resp.json()
    feb12_markets = [m for m in markets if "February 12" in m.get("question", "")]
    
    print(f"Found {len(feb12_markets)} closed Feb 12 markets")
    
    for m in feb12_markets[:10]:
        q = m.get("question", "")
        if "temperature" in q.lower():
            prices = m.get("outcomePrices", "[]")
            if isinstance(prices, str):
                prices = json.loads(prices)
            
            yes_p = float(prices[0]) if len(prices) > 0 else 0
            no_p = float(prices[1]) if len(prices) > 1 else 0
            
            print(f"\n  {q[:60]}...")
            print(f"    YES={yes_p:.2f}, NO={no_p:.2f}")
            
            if yes_p > 0.5:
                print(f"    Resolved: YES")
            else:
                print(f"    Resolved: NO")
