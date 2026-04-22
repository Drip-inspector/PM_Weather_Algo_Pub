"""Check current prices for Feb 12 positions."""
import asyncio
import sqlite3
from src.data import polymarket_api

async def check_prices():
    conn = sqlite3.connect('data/live_trading.db')
    c = conn.cursor()
    
    # Get Feb 12 positions
    c.execute('''
        SELECT bracket_title, yes_token_id, no_token_id, entry_price
        FROM trades 
        WHERE status = 'open' AND bracket_title LIKE '%February 12%'
    ''')
    
    positions = c.fetchall()
    conn.close()
    
    print('=== FEB 12 MARKET PRICES ===')
    print()
    
    for title, yes_token, no_token, entry in positions:
        short = title.replace('Will the highest temperature in ', '')[:45]
        print(f'{short}')
        print(f'  Entry (NO): ${entry:.2f}')
        
        if yes_token and no_token:
            prices = await polymarket_api.get_bracket_clob_prices(yes_token, no_token)
            yes_bid = prices.get('yes_bid')
            yes_ask = prices.get('yes_ask')
            no_bid = prices.get('no_bid')
            no_ask = prices.get('no_ask')
            
            print(f'  YES: bid=${yes_bid or 0:.2f} ask=${yes_ask or 0:.2f}')
            print(f'  NO:  bid=${no_bid or 0:.2f} ask=${no_ask or 0:.2f}')
            
            # If YES bid is 0 or near 0, market resolved NO (we won)
            if yes_bid is not None and yes_bid < 0.05:
                print(f'  >>> RESOLVED: YES=0, NO wins! <<<')
            elif no_bid is not None and no_bid < 0.05:
                print(f'  >>> RESOLVED: NO=0, YES wins (we lost)')
            else:
                print(f'  >>> Still trading or pending resolution')
        
        print()

asyncio.run(check_prices())
