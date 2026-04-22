"""Check token balances for open positions."""
import asyncio
import sqlite3
from src.execution.polymarket_client import PolymarketClient

async def check_tokens():
    client = PolymarketClient()
    
    conn = sqlite3.connect('data/live_trading.db')
    c = conn.cursor()
    
    # Get open positions with token IDs
    c.execute('''
        SELECT bracket_title, clob_token_id, shares, quantity
        FROM trades WHERE status = 'open'
    ''')
    
    print('=== TOKEN BALANCES ===')
    for title, token_id, db_shares, cost in c.fetchall():
        short = title.replace('Will the highest temperature in ', '')[:40]
        
        if token_id:
            actual = await client.get_token_balance(token_id)
            print(f'{short}')
            print(f'  DB shares: {db_shares:.2f}, Actual: {actual:.2f}, Cost: ${cost:.2f}')
            if actual < 0.01:
                print(f'  STATUS: REDEEMED (shares = 0)')
            print()
        else:
            print(f'{short}: No token ID')
    
    conn.close()

asyncio.run(check_tokens())
