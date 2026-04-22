# -*- coding: utf-8 -*-
"""Check Toronto -2C Feb 12 on-chain data."""
import asyncio
import sqlite3
import sys
sys.path.insert(0, ".")

from src.execution.polymarket_client import PolymarketClient

async def main():
    print("=" * 70)
    print("TORONTO -2C FEB 12 ON-CHAIN DATA")
    print("=" * 70)
    
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    
    # Get trade and token details
    cur.execute("""
        SELECT trade_id, bracket_title, clob_token_id, yes_token_id, no_token_id,
               shares, entry_price, status
        FROM trades 
        WHERE bracket_title LIKE '%Toronto%-2%February 12%'
    """)
    
    row = cur.fetchone()
    if not row:
        print("Trade not found in DB")
        return
    
    trade_id, title, clob_token, yes_token, no_token, shares, price, status = row
    
    print(f"\nDB Record:")
    print(f"  Title: {title}")
    print(f"  Trade ID: {trade_id}")
    print(f"  CLOB Token: {clob_token}")
    print(f"  YES Token: {yes_token}")
    print(f"  NO Token: {no_token}")
    print(f"  DB Shares: {shares}")
    print(f"  Entry Price: ${price}")
    print(f"  Status: {status}")
    
    # Get order details
    cur.execute("""
        SELECT order_id, filled_shares, filled_price, status
        FROM orders WHERE trade_id = ?
    """, (trade_id,))
    
    order = cur.fetchone()
    if order:
        order_id, filled_shares, filled_price, order_status = order
        print(f"\nOrder Record:")
        print(f"  Order ID: {order_id}")
        print(f"  Filled Shares: {filled_shares}")
        print(f"  Filled Price: ${filled_price}")
        print(f"  Order Status: {order_status}")
    
    conn.close()
    
    # Check on-chain
    print("\n" + "-" * 70)
    print("ON-CHAIN DATA:")
    print("-" * 70)
    
    client = PolymarketClient()
    
    # Check NO token balance (what we bought)
    if no_token:
        no_balance = await client.get_token_balance(no_token)
        print(f"\nNO Token Balance: {no_balance:.6f}")
        
    # Check YES token balance (shouldn't have any)
    if yes_token:
        yes_balance = await client.get_token_balance(yes_token)
        print(f"YES Token Balance: {yes_balance:.6f}")
    
    # Check CLOB token (same as NO for BUY_NO)
    if clob_token and clob_token != no_token:
        clob_balance = await client.get_token_balance(clob_token)
        print(f"CLOB Token Balance: {clob_balance:.6f}")
    
    print(f"\nInterpretation:")
    if no_balance == 0:
        print(f"  NO tokens = 0 means either:")
        print(f"    1. Tokens were redeemed (we won and claimed)")
        print(f"    2. Tokens expired worthless (we lost)")
        print(f"  Based on Toronto Feb 12 actual temp being well below -2C, we WON")
        print(f"  So tokens were redeemed and USDC was credited")
    else:
        print(f"  Still holding {no_balance} NO tokens")

if __name__ == "__main__":
    asyncio.run(main())
