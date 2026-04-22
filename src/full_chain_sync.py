#!/usr/bin/env python3
"""Full chain sync - reconcile DB with on-chain reality."""
import os
import sys
import asyncio
import sqlite3
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

async def main():
    from .execution.polymarket_client import PolymarketClient
    
    client = PolymarketClient()
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    
    print("=" * 60)
    print("FULL CHAIN SYNC - Reconciling DB with on-chain data")
    print("=" * 60)
    
    # Get USDC balance
    usdc = await client.get_usdc_balance()
    print(f"\nUSDC Balance: ${usdc:.2f}")
    
    # Get all trades from DB
    cur.execute("""
        SELECT trade_id, bracket_title, direction, shares, entry_price, 
               quantity, entry_cost_usd, status, realized_pnl,
               clob_token_id, yes_token_id, no_token_id
        FROM trades
        ORDER BY timestamp DESC
    """)
    trades = cur.fetchall()
    
    print(f"\nProcessing {len(trades)} trades in DB...\n")
    
    open_positions = []
    closed_positions = []
    total_cost = 0
    total_pnl = 0
    
    for trade in trades:
        (trade_id, title, direction, db_shares, entry_price, 
         quantity, entry_cost_usd, status, realized_pnl,
         clob_token, yes_token, no_token) = trade
        
        # Get correct token based on direction
        if direction == 'BUY_NO':
            token_id = clob_token or no_token
        else:
            token_id = clob_token or yes_token
        
        if not token_id:
            print(f"  SKIP (no token): {title[:50]}...")
            continue
        
        # Get on-chain balance
        onchain_shares = await client.get_token_balance(token_id)
        
        # Calculate cost (use entry_cost_usd if available, else shares * price)
        cost = entry_cost_usd if entry_cost_usd else (db_shares * entry_price if entry_price else quantity)
        
        title_short = title[:50] if title else "Unknown"
        
        if onchain_shares > 0.01:
            # Position is OPEN on-chain
            if status != 'open':
                print(f"  FIX STATUS: {title_short}... -> open")
                cur.execute("UPDATE trades SET status = 'open' WHERE trade_id = ?", (trade_id,))
            
            # Update shares to match chain
            if abs(db_shares - onchain_shares) > 0.01:
                print(f"  FIX SHARES: {title_short}... {db_shares:.2f} -> {onchain_shares:.2f}")
                cur.execute("UPDATE trades SET shares = ? WHERE trade_id = ?", (onchain_shares, trade_id))
            
            # Make sure quantity (exposure field) matches cost
            if quantity != cost and cost:
                cur.execute("UPDATE trades SET quantity = ? WHERE trade_id = ?", (cost, trade_id))
            
            total_cost += cost if cost else 0
            open_positions.append({
                'title': title_short,
                'shares': onchain_shares,
                'cost': cost or 0
            })
            
        else:
            # Position is CLOSED on-chain (balance = 0)
            if status == 'open' or status == 'resolved_unknown':
                # Was open, now closed - mark as redeemed
                # If we don't know the P&L, we need to calculate it
                # For BUY_NO: win means we got 1.0 per share back
                # For now, assume if balance is 0 and was open, it resolved
                
                # Estimate P&L: if we had shares and now have 0, either:
                # - Won: got back shares * $1.00
                # - Lost: got back $0
                # We can't know which without checking resolution, so mark as redeemed
                
                print(f"  MARK REDEEMED: {title_short}...")
                cur.execute("""
                    UPDATE trades SET status = 'redeemed', shares = 0 
                    WHERE trade_id = ?
                """, (trade_id,))
                status = 'redeemed'
            
            # Calculate P&L for closed positions
            pnl = realized_pnl if realized_pnl else 0
            total_pnl += pnl
            closed_positions.append({
                'title': title_short,
                'pnl': pnl,
                'status': status
            })
    
    conn.commit()
    
    # Print summary
    print("\n" + "=" * 60)
    print("OPEN POSITIONS (on-chain)")
    print("=" * 60)
    for p in open_positions:
        print(f"  ${p['cost']:.2f} - {p['shares']:.2f} shares - {p['title']}...")
    
    print(f"\nTOTAL OPEN EXPOSURE: ${total_cost:.2f}")
    print(f"OPEN POSITIONS: {len(open_positions)}")
    
    print("\n" + "=" * 60)
    print("CLOSED POSITIONS")
    print("=" * 60)
    wins = 0
    losses = 0
    for p in closed_positions:
        result = "WIN" if p['pnl'] > 0 else "LOSS" if p['pnl'] < 0 else "???"
        if p['pnl'] > 0:
            wins += 1
        elif p['pnl'] < 0:
            losses += 1
        print(f"  [{result}] ${p['pnl']:+.2f} - {p['title']}...")
    
    print(f"\nTOTAL REALIZED P&L: ${total_pnl:.2f}")
    print(f"CLOSED POSITIONS: {len(closed_positions)}")
    print(f"WIN RATE: {wins}/{wins+losses} ({100*wins/(wins+losses) if (wins+losses) > 0 else 0:.1f}%)")
    
    print("\n" + "=" * 60)
    print("PORTFOLIO SUMMARY")
    print("=" * 60)
    print(f"  USDC Balance: ${usdc:.2f}")
    print(f"  Open Position Cost: ${total_cost:.2f}")
    print(f"  Realized P&L: ${total_pnl:.2f}")
    print(f"  Estimated Portfolio: ${usdc + total_cost:.2f}")
    
    # Update the quantity field for all open positions to fix exposure tracking
    cur.execute("""
        SELECT SUM(quantity) FROM trades WHERE status = 'open'
    """)
    db_exposure = cur.fetchone()[0] or 0
    print(f"\n  DB Exposure (quantity sum): ${db_exposure:.2f}")
    
    conn.close()
    print("\nSync complete!")

if __name__ == "__main__":
    asyncio.run(main())
