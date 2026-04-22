# -*- coding: utf-8 -*-
"""Check Seoul token balance on chain."""
import asyncio
import sqlite3
import sys
sys.path.insert(0, ".")

from src.execution.polymarket_client import PolymarketClient

async def main():
    print("Checking Seoul position on chain...")
    
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT trade_id, bracket_title, direction, shares, entry_price, clob_token_id, status
        FROM trades WHERE bracket_title LIKE '%Seoul%'
    """)
    
    row = cur.fetchone()
    if not row:
        print("No Seoul trade found")
        return
    
    trade_id, title, direction, shares, price, token_id, status = row
    print(f"Trade: {title}")
    print(f"Direction: {direction}")
    print(f"DB shares: {shares}")
    print(f"DB status: {status}")
    print(f"Token ID: {token_id}")
    
    client = PolymarketClient()
    
    # Check chain balance
    balance = await client.get_token_balance(token_id)
    print(f"\nChain balance: {balance:.4f} tokens")
    
    if balance > 0.01:
        print(f"[HAS TOKENS] Worth: ${balance * 1.0:.2f} if market resolved in our favor")
    else:
        print(f"[NO TOKENS] Either redeemed or worthless")
    
    # Also check USDC
    usdc = await client.get_usdc_balance()
    print(f"\nCurrent USDC: ${usdc:.2f}")
    
    conn.close()

if __name__ == "__main__":
    asyncio.run(main())
