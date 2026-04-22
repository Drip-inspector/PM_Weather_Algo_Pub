#!/usr/bin/env python3
"""Verify specific token balances on-chain using the Weather Algo's client."""
import os
import sys
import asyncio
import sqlite3

# Add src to path for imports
sys.path.insert(0, 'src')
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

async def main():
    # Import the actual PolymarketClient used by the bot
    from execution.polymarket_client import PolymarketClient
    
    client = PolymarketClient()
    print(f"Wallet: {client.wallet_address}\n")
    
    # Get USDC balance
    usdc = await client.get_usdc_balance()
    print(f"USDC Balance: ${usdc:.2f}\n")
    
    # Get our positions from DB
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT bracket_title, shares, clob_token_id, yes_token_id, no_token_id, direction, status, entry_price
        FROM trades 
        ORDER BY timestamp DESC
    """)
    trades = cur.fetchall()
    
    total_onchain = 0
    total_value = 0
    
    print("=== ALL POSITIONS ===\n")
    
    for title, db_shares, clob_token, yes_token, no_token, direction, status, entry_price in trades:
        # Get the right token based on direction
        if direction == 'BUY_NO':
            token_id = clob_token or no_token
        else:
            token_id = clob_token or yes_token
        
        if not token_id:
            continue
        
        # Get on-chain balance
        onchain = await client.get_token_balance(token_id)
        
        print(f"{title[:60]}...")
        print(f"  Status: {status} | Direction: {direction}")
        print(f"  DB: {db_shares:.2f} shares @ ${entry_price:.2f} | Chain: {onchain:.2f} shares")
        
        if onchain > 0.01:
            value = onchain * 1.0  # Value if wins
            total_onchain += onchain
            total_value += value
            print(f"  >> HOLDING: {onchain:.2f} shares worth ${value:.2f} (if wins)")
        elif db_shares > 0.01 and status not in ('redeemed', 'closed', 'resolved_lost'):
            print(f"  >> MISMATCH: DB has {db_shares:.2f} but chain has 0!")
        
        print()
    
    conn.close()
    
    print(f"{'='*60}")
    print(f"USDC BALANCE: ${usdc:.2f}")
    print(f"TOTAL ON-CHAIN SHARES: {total_onchain:.2f}")
    print(f"POSITION VALUE (if all win): ${total_value:.2f}")
    print(f"TOTAL PORTFOLIO: ${usdc + total_value:.2f}")
    print(f"{'='*60}")

if __name__ == "__main__":
    asyncio.run(main())
