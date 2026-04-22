#!/usr/bin/env python3
"""Check on-chain data using authenticated CLOB client."""
import os
import sys
import asyncio

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))
os.chdir(os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

async def main():
    from execution.polymarket_client import PolymarketClient
    import sqlite3
    
    client = PolymarketClient()
    print(f"Wallet: {client.wallet_address}")
    
    # Get all token IDs from our trades DB
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT trade_id, bracket_id, bracket_title, direction, shares, entry_price, 
               status, realized_pnl, clob_token_id, yes_token_id, no_token_id
        FROM trades 
        ORDER BY timestamp DESC
    """)
    trades = cur.fetchall()
    
    print(f"\n=== CHECKING {len(trades)} TRADES ===\n")
    
    total_onchain_value = 0
    total_realized = 0
    
    for trade in trades:
        trade_id, bracket_id, title, direction, db_shares, entry_price, status, pnl, clob_token, yes_token, no_token = trade
        
        # Determine which token to check based on direction
        token_id = clob_token or (no_token if direction == 'BUY_NO' else yes_token)
        
        if not token_id:
            print(f"  No token ID for: {title[:50]}...")
            continue
            
        # Get on-chain balance
        try:
            balance = client.clob_client.get_balance(token_id)
            onchain_shares = float(balance) if balance else 0
        except Exception as e:
            onchain_shares = 0
            
        # Calculate value
        if onchain_shares > 0.01:
            # Still holding - calculate current value
            # For NO tokens at 1.0 price = $1 per share on resolution
            value = onchain_shares * 1.0  # Assume will resolve in our favor
            total_onchain_value += value
            print(f"OPEN: {title[:55]}...")
            print(f"      On-chain: {onchain_shares:.2f} shares | Entry: ${entry_price:.2f} | DB: {db_shares:.2f}")
            print(f"      Status: {status} | Value if wins: ${value:.2f}")
        elif status in ('redeemed', 'closed') and pnl is not None:
            # Already redeemed
            total_realized += pnl
            sign = '+' if pnl > 0 else ''
            print(f"CLOSED: {title[:50]}... | P&L: {sign}${pnl:.2f}")
        elif db_shares > 0.01 and onchain_shares < 0.01:
            # DB says we have shares but chain shows 0 - likely redeemed
            print(f"REDEEMED?: {title[:50]}...")
            print(f"           DB: {db_shares:.2f} shares | Chain: {onchain_shares:.2f}")
    
    print(f"\n{'='*60}")
    print(f"TOTAL ON-CHAIN VALUE (open positions): ${total_onchain_value:.2f}")
    print(f"TOTAL REALIZED P&L (closed): ${total_realized:.2f}")
    print(f"{'='*60}")
    
    conn.close()

if __name__ == "__main__":
    asyncio.run(main())
