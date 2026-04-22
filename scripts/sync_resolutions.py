# -*- coding: utf-8 -*-
"""Sync position resolutions with Polymarket.

Checks which markets have resolved and updates DB accordingly.
Sends Discord alert if there are positions needing redemption.
"""

import asyncio
import sys
import io
import os
import requests
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc)
from pathlib import Path

# Fix encoding for Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.core.config import Config
from src.core.database import Database
from src.monitoring import alerts


async def check_market_resolution(market_id: str) -> dict:
    """Check if a market has resolved and get the outcome.
    
    Returns dict with:
        - resolved: bool
        - yes_won: bool (if resolved)
        - no_won: bool (if resolved)
    """
    try:
        # First try gamma API
        url = f"https://gamma-api.polymarket.com/markets/{market_id}"
        resp = requests.get(url, timeout=10)
        
        if resp.status_code == 200:
            market = resp.json()
            is_closed = market.get("closed", False)
            
            if not is_closed:
                return {"resolved": False}
            
            # Get outcome prices
            outcome_prices = market.get("outcomePrices", "[]")
            if isinstance(outcome_prices, str):
                import json
                outcome_prices = json.loads(outcome_prices)
            
            yes_price = float(outcome_prices[0]) if len(outcome_prices) > 0 else 0
            no_price = float(outcome_prices[1]) if len(outcome_prices) > 1 else 0
            
            return {
                "resolved": True,
                "yes_won": yes_price > 0.5,
                "no_won": no_price > 0.5,
                "yes_price": yes_price,
                "no_price": no_price,
            }
    except Exception as e:
        print(f"  Error checking market {market_id}: {e}")
    
    return {"resolved": False}


async def main():
    print("=" * 70)
    print("RESOLUTION SYNC")
    print(f"Time: {datetime.now().isoformat()} UTC")
    print("=" * 70)
    
    # Load config via yaml directly (avoid Config class init issues)
    import yaml
    with open("config/settings.yaml", 'r') as f:
        config_data = yaml.safe_load(f)
    
    class SimpleConfig:
        def __init__(self, data):
            self._data = data
        def get(self, key, default=None):
            keys = key.split('.')
            val = self._data
            for k in keys:
                if isinstance(val, dict):
                    val = val.get(k)
                else:
                    return default
            return val if val is not None else default
    
    config = SimpleConfig(config_data)
    db = Database("data/live_trading.db")
    
    # Get open trades
    trades = await db.get_open_trades_with_tokens()
    
    if not trades:
        print("\nNo open positions to check.")
        return
    
    print(f"\nChecking {len(trades)} open positions...")
    print("-" * 70)
    
    resolved_wins = []
    resolved_losses = []
    still_open = []
    
    for trade in trades:
        trade_id = trade["trade_id"]
        market_id = trade["market_id"]
        bracket_title = trade.get("bracket_title", "Unknown").replace('\u00b0', 'deg')
        direction = trade.get("direction", "")
        shares = trade.get("shares", 0) or 0
        entry_price = trade.get("entry_price", 0) or 0
        
        print(f"\n{bracket_title[:60]}...")
        print(f"  Direction: {direction} | Shares: {shares:.2f} | Entry: ${entry_price:.4f}")
        
        # Check resolution
        result = await check_market_resolution(market_id)
        
        if not result["resolved"]:
            print("  Status: OPEN (not resolved)")
            still_open.append(trade)
            continue
        
        # Determine if we won
        if "NO" in direction:
            won = result["no_won"]
        else:
            won = result["yes_won"]
        
        # Calculate P&L
        entry_cost = shares * entry_price
        payout = shares * 1.0 if won else 0
        pnl = payout - entry_cost
        
        if won:
            print(f"  Status: RESOLVED - WON!")
            print(f"  Payout: ${payout:.2f} | P&L: ${pnl:+.2f}")
            print(f"  --> NEEDS REDEMPTION")
            
            # Update DB
            await db.update_trade_resolved(trade_id, "resolved_won", pnl)
            resolved_wins.append({
                "trade": trade,
                "payout": payout,
                "pnl": pnl,
            })
        else:
            print(f"  Status: RESOLVED - LOST")
            print(f"  P&L: ${pnl:+.2f} (tokens worthless)")
            
            # Update DB
            await db.update_trade_resolved(trade_id, "resolved_lost", pnl)
            resolved_losses.append({
                "trade": trade,
                "pnl": pnl,
            })
    
    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Still open: {len(still_open)}")
    print(f"Resolved wins: {len(resolved_wins)}")
    print(f"Resolved losses: {len(resolved_losses)}")
    
    if resolved_wins:
        total_unredeemed = sum(r["payout"] for r in resolved_wins)
        total_pnl = sum(r["pnl"] for r in resolved_wins)
        print(f"\nUNREDEEMED VALUE: ${total_unredeemed:.2f}")
        print(f"P&L from wins: ${total_pnl:+.2f}")
    
    if resolved_losses:
        total_loss = sum(r["pnl"] for r in resolved_losses)
        print(f"P&L from losses: ${total_loss:+.2f}")
    
    # Send Discord alert if there are new resolutions
    if resolved_wins or resolved_losses:
        webhook_url = config.get("monitoring.discord_webhook_live")
        if webhook_url:
            message = "🎲 **MARKETS RESOLVED**\n\n"
            
            for r in resolved_wins:
                title = r["trade"]["bracket_title"][:50].replace('\u00b0', 'deg')
                message += f"✅ **WON**: {title}\n"
                message += f"   Payout: ${r['payout']:.2f} | P&L: ${r['pnl']:+.2f}\n\n"
            
            for r in resolved_losses:
                title = r["trade"]["bracket_title"][:50].replace('\u00b0', 'deg')
                message += f"❌ **LOST**: {title}\n"
                message += f"   P&L: ${r['pnl']:+.2f}\n\n"
            
            if resolved_wins:
                total = sum(r["payout"] for r in resolved_wins)
                message += f"\n💰 **ACTION REQUIRED**: ${total:.2f} needs redemption!\n"
                message += "→ https://polymarket.com/portfolio"
            
            await alerts.send_discord_alert(webhook_url, message)
            print("\nDiscord alert sent!")
    
    # Get full summary
    summary = await db.get_resolution_summary()
    print(f"\nOverall status:")
    print(f"  Open: {summary['open']}")
    print(f"  Won (unredeemed): {summary['resolved_won']}")
    print(f"  Lost: {summary['resolved_lost']}")
    print(f"  Redeemed: {summary['redeemed']}")
    print(f"  Total P&L: ${summary['total_pnl']:+.2f}")
    print(f"  Unredeemed value: ${summary['unredeemed_value']:.2f}")


if __name__ == "__main__":
    asyncio.run(main())
