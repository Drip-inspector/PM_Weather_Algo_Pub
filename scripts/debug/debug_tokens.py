"""Debug token IDs and order books."""
import asyncio
import aiohttp
from py_clob_client.client import ClobClient

async def test():
    # Token from error log - Toronto 2C Feb 13
    token = '55246453405543378328875023162403348167553519021061615583598975469281439700108'
    
    print(f"Testing token: {token[:30]}...")
    
    # Method 1: py_clob_client
    clob = ClobClient(host="https://clob.polymarket.com", chain_id=137)
    book = clob.get_order_book(token)
    print(f"\npy_clob_client OrderBookSummary:")
    print(f"  bids type: {type(book.bids)}")
    print(f"  asks type: {type(book.asks)}")
    if book.bids:
        print(f"  First 3 bids: {[(b.price, b.size) for b in book.bids[:3]]}")
        print(f"  Last 3 bids: {[(b.price, b.size) for b in book.bids[-3:]]}")
    if book.asks:
        print(f"  First 3 asks: {[(a.price, a.size) for a in book.asks[:3]]}")
        print(f"  Last 3 asks: {[(a.price, a.size) for a in book.asks[-3:]]}")
    
    # Method 2: Direct REST API call
    async with aiohttp.ClientSession() as session:
        url = 'https://clob.polymarket.com/book'
        params = {'token_id': token}
        async with session.get(url, params=params) as resp:
            data = await resp.json()
            bids = data.get('bids', [])
            asks = data.get('asks', [])
            print(f"\nDirect REST API:")
            print(f"  Total bids: {len(bids)}")
            print(f"  Total asks: {len(asks)}")
            print(f"  First 3 asks: {asks[:3]}")
            print(f"  Last 3 asks: {asks[-3:]}")
            
            if bids:
                best_bid = max(float(b['price']) for b in bids)
                print(f"  Best bid (max): {best_bid}")
            if asks:
                best_ask = min(float(a['price']) for a in asks)
                print(f"  Best ask (min): {best_ask}")

asyncio.run(test())
