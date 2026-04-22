"""Independent price verification - compares our CLOB prices to actual market."""
import asyncio
import aiohttp
import json
from datetime import datetime

async def verify_prices():
    """Compare our CLOB fetch to actual Polymarket prices."""
    results = []
    
    test_markets = [
        ('highest-temperature-in-atlanta-on-february-12-2026', 'Atlanta Feb 12'),
        ('highest-temperature-in-chicago-on-february-11-2026', 'Chicago Feb 11'),
        ('highest-temperature-in-miami-on-february-12-2026', 'Miami Feb 12'),
    ]
    
    async with aiohttp.ClientSession() as session:
        for slug, label in test_markets:
            try:
                # Get market from Gamma API
                url = 'https://gamma-api.polymarket.com/events'
                async with session.get(url, params={'slug': slug}) as resp:
                    data = await resp.json()
                    if not data:
                        results.append(f"{label}: Market not found")
                        continue
                    
                    event = data[0]
                    market_results = []
                    
                    # Check first 3 brackets
                    for market in event.get('markets', [])[:3]:
                        question = market.get('question', '')[:40]
                        
                        # API price
                        outcome_prices = market.get('outcomePrices', '[]')
                        if isinstance(outcome_prices, str):
                            outcome_prices = json.loads(outcome_prices)
                        api_yes = float(outcome_prices[0]) if outcome_prices else None
                        
                        # CLOB price
                        token_ids = market.get('clobTokenIds', '[]')
                        if isinstance(token_ids, str):
                            token_ids = json.loads(token_ids)
                        
                        if token_ids:
                            async with session.get(f'https://clob.polymarket.com/book?token_id={token_ids[0]}') as bresp:
                                bdata = await bresp.json()
                                asks = bdata.get('asks', [])
                                clob_yes_ask = min((float(a['price']) for a in asks), default=None) if asks else None
                        else:
                            clob_yes_ask = None
                        
                        # Compare
                        if api_yes is not None and clob_yes_ask is not None:
                            diff = abs(clob_yes_ask - api_yes)
                            status = "OK" if diff < 0.05 else "DRIFT"
                            market_results.append(f"  {question}... API:{api_yes:.2f} CLOB:{clob_yes_ask:.2f} [{status}]")
                        else:
                            market_results.append(f"  {question}... MISSING DATA")
                    
                    results.append(f"{label}:")
                    results.extend(market_results)
                    
            except Exception as e:
                results.append(f"{label}: ERROR - {e}")
    
    return results

async def main():
    print(f"\n=== Price Verification {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC ===")
    results = await verify_prices()
    for line in results:
        print(line)
    print()

if __name__ == "__main__":
    asyncio.run(main())
