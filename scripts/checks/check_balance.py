"""Check wallet balance."""
import asyncio
from src.execution.polymarket_client import PolymarketClient

async def check_balances():
    client = PolymarketClient()
    
    # Get USDC balance
    usdc = await client.get_usdc_balance()
    print(f'Current USDC balance: ${usdc:.2f}')
    
asyncio.run(check_balances())
