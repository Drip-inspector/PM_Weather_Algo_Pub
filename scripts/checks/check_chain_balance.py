import asyncio
import os
from dotenv import load_dotenv
load_dotenv()

from src.execution.polymarket_client import PolymarketClient

async def check_chain():
    client = PolymarketClient()
    
    # Get USDC balance
    balance = await client.get_usdc_balance()
    print(f'USDC Balance: ${balance:.2f}')

asyncio.run(check_chain())
