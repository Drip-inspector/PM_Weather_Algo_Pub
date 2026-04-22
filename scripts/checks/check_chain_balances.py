# -*- coding: utf-8 -*-
"""Check actual on-chain token balances."""
import asyncio
import sqlite3
import os
import sys

sys.path.insert(0, ".")

from src.execution.polymarket_client import PolymarketClient, CLOB_AVAILABLE

async def main():
    if not CLOB_AVAILABLE:
        print("CLOB client not available")
        return
    
    print("=" * 70)
    print("CHECKING ON-CHAIN TOKEN BALANCES")
    print("=" * 70)
    
    # Initialize client
    client = PolymarketClient()
    
    # Get USDC balance
    usdc = await client.get_usdc_balance()
    print(f"\nUSDC Balance: ${usdc:.2f}")
    
    # Get all token IDs from DB
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT trade_id, bracket_title, shares, entry_price, direction, clob_token_id
        FROM trades
    """)
    trades = cur.fetchall()
    conn.close()
    
    print(f"\nChecking {len(trades)} positions...")
    print("-" * 70)
    
    total_value = 0.0
    unredeemed = []
    
    for trade_id, title, db_shares, price, direction, token_id in trades:
        title_clean = (title or "Unknown").replace('\u00b0', 'deg')
        db_shares = db_shares or 0
        price = price or 0
        
        print(f"\n{title_clean[:55]}...")
        print(f"  DB shares: {db_shares:.2f} | Token: {token_id[:20] if token_id else 'None'}...")
        
        if not token_id:
            print(f"  No token ID - skipping")
            continue
        
        # Check actual chain balance
        actual_balance = await client.get_token_balance(token_id)
        print(f"  Chain balance: {actual_balance:.2f} tokens")
        
        if actual_balance > 0.01:
            # Calculate value (assuming winning tokens redeem at $1)
            value = actual_balance * 1.0
            total_value += value
            
            # Check if this is a resolved market (would have $1 redemption value)
            # vs active market (value depends on current price)
            
            if db_shares > 0 and abs(actual_balance - db_shares) > 0.1:
                print(f"  [MISMATCH] DB: {db_shares:.2f} vs Chain: {actual_balance:.2f}")
            
            unredeemed.append({
                "title": title_clean,
                "shares": actual_balance,
                "value": value,
            })
        else:
            if db_shares > 0:
                print(f"  [EMPTY] Tokens gone (redeemed or lost)")
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"USDC Balance: ${usdc:.2f}")
    print(f"Token positions: {len(unredeemed)}")
    print(f"Total token value (at $1/token): ${total_value:.2f}")
    
    if unredeemed:
        print("\nPositions with tokens:")
        for p in unredeemed:
            print(f"  {p['title'][:50]} | {p['shares']:.2f} tokens")


if __name__ == "__main__":
    asyncio.run(main())
