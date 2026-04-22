"""Check if markets have resolved on Polymarket."""
import asyncio
import aiohttp
import sqlite3

async def check_resolutions():
    conn = sqlite3.connect('data/live_trading.db')
    c = conn.cursor()
    
    # Get Feb 12 positions with token IDs
    c.execute('''
        SELECT bracket_title, clob_token_id, yes_token_id, no_token_id
        FROM trades 
        WHERE status = 'open' AND bracket_title LIKE '%February 12%'
    ''')
    
    positions = c.fetchall()
    conn.close()
    
    print('=== CHECKING POLYMARKET RESOLUTION STATUS ===')
    print()
    
    async with aiohttp.ClientSession() as session:
        for title, clob_token, yes_token, no_token in positions:
            short = title.replace('Will the highest temperature in ', '')[:50]
            print(f'{short}')
            
            # Check CLOB API for book status
            if clob_token:
                url = f'https://clob.polymarket.com/book'
                params = {'token_id': clob_token}
                try:
                    async with session.get(url, params=params) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            # Check if book is empty (resolved markets have no orders)
                            bids = data.get('bids', [])
                            asks = data.get('asks', [])
                            print(f'  Order book: {len(bids)} bids, {len(asks)} asks')
                            if len(bids) == 0 and len(asks) == 0:
                                print(f'  STATUS: LIKELY RESOLVED (empty book)')
                            else:
                                print(f'  STATUS: Still trading')
                        else:
                            print(f'  API status: {resp.status}')
                except Exception as e:
                    print(f'  Error: {e}')
            
            print()

asyncio.run(check_resolutions())
