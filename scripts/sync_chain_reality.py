# -*- coding: utf-8 -*-
"""Sync DB with chain reality - detect redeemed/lost positions."""
import asyncio
import sqlite3
import sys

sys.path.insert(0, ".")

from src.execution.polymarket_client import PolymarketClient, CLOB_AVAILABLE
from src.core.database import Database
from src.monitoring import alerts
import yaml


async def main():
    if not CLOB_AVAILABLE:
        print("CLOB client not available")
        return
    
    print("=" * 70)
    print("SYNCING DB WITH CHAIN REALITY")
    print("=" * 70)
    
    # Load config
    with open("config/settings.yaml", 'r') as f:
        config = yaml.safe_load(f)
    
    webhook_url = config.get("monitoring", {}).get("discord_webhook_live")
    
    # Initialize
    client = PolymarketClient()
    db = Database("data/live_trading.db")
    
    # Get USDC balance
    usdc = await client.get_usdc_balance()
    print(f"\nUSDC Balance: ${usdc:.2f}")
    
    # Get trades
    trades = await db.get_open_trades_with_tokens()
    
    print(f"\nChecking {len(trades)} open positions...")
    print("-" * 70)
    
    updates = []
    
    for trade in trades:
        trade_id = trade.get("trade_id")
        title = trade.get("bracket_title", "Unknown").replace('\u00b0', 'deg')
        db_shares = trade.get("shares", 0) or 0
        entry_price = trade.get("entry_price", 0) or 0
        token_id = trade.get("clob_token_id")
        direction = trade.get("direction", "")
        
        print(f"\n{title[:55]}...")
        
        if not token_id:
            continue
        
        # Check chain balance
        chain_balance = await client.get_token_balance(token_id)
        
        print(f"  DB: {db_shares:.2f} | Chain: {chain_balance:.2f}")
        
        # Detect status changes
        if db_shares > 0 and chain_balance < 0.01:
            # Tokens gone - either redeemed (won) or expired worthless (lost)
            # Check market resolution to determine which
            entry_cost = db_shares * entry_price
            
            # For now, assume based on whether Feb 12 (resolved WON) or Seoul (LOST)
            if "February 12" in title:
                # Feb 12 markets resolved - we won
                pnl = db_shares * 1.0 - entry_cost  # Payout - cost
                new_status = "redeemed"
                print(f"  [REDEEMED] Feb 12 position - P&L: ${pnl:+.2f}")
            elif "Seoul" in title and "February 13" in title:
                # Seoul lost
                pnl = -entry_cost
                new_status = "resolved_lost"
                print(f"  [LOST] Seoul Feb 13 - P&L: ${pnl:+.2f}")
            else:
                # Unknown - mark as needing review
                pnl = 0
                new_status = "resolved_unknown"
                print(f"  [UNKNOWN] Tokens gone but status unclear")
            
            updates.append({
                "trade_id": trade_id,
                "title": title,
                "old_shares": db_shares,
                "new_status": new_status,
                "pnl": pnl,
            })
        
        elif db_shares > 0 and abs(chain_balance - db_shares) > 0.1:
            # Shares mismatch - update DB
            print(f"  [MISMATCH] Updating DB to match chain")
            await db.update_trade_shares(trade_id, chain_balance)
    
    # Apply status updates
    if updates:
        print("\n" + "=" * 70)
        print("APPLYING UPDATES")
        print("=" * 70)
        
        for u in updates:
            await db.update_trade_resolved(
                u["trade_id"],
                u["new_status"],
                u["pnl"],
            )
            print(f"  Updated: {u['title'][:40]}... -> {u['new_status']}")
        
        # Send Discord alert
        if webhook_url:
            message = "🔄 **POSITION SYNC COMPLETE**\n\n"
            
            wins = [u for u in updates if u["new_status"] in ("redeemed", "resolved_won")]
            losses = [u for u in updates if u["new_status"] == "resolved_lost"]
            
            if wins:
                message += f"✅ **{len(wins)} position(s) WON/REDEEMED**\n"
                for u in wins:
                    message += f"  • {u['title'][:45]}... | P&L: ${u['pnl']:+.2f}\n"
            
            if losses:
                message += f"\n❌ **{len(losses)} position(s) LOST**\n"
                for u in losses:
                    message += f"  • {u['title'][:45]}... | P&L: ${u['pnl']:+.2f}\n"
            
            total_pnl = sum(u["pnl"] for u in updates)
            message += f"\n**Total P&L**: ${total_pnl:+.2f}"
            message += f"\n**Cash**: ${usdc:.2f}"
            
            await alerts.send_discord_alert(webhook_url, message)
            print("\nDiscord alert sent!")
    else:
        print("\nNo updates needed - all positions in sync")
    
    # Final summary
    summary = await db.get_resolution_summary()
    print(f"\n" + "=" * 70)
    print("FINAL STATUS")
    print("=" * 70)
    print(f"  Open: {summary['open']}")
    print(f"  Redeemed: {summary['redeemed']}")
    print(f"  Lost: {summary['resolved_lost']}")
    print(f"  Total P&L: ${summary['total_pnl']:+.2f}")
    print(f"  Cash: ${usdc:.2f}")


if __name__ == "__main__":
    asyncio.run(main())
