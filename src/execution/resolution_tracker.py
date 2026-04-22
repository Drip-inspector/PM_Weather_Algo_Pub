# -*- coding: utf-8 -*-
"""Resolution tracker for live positions.

Detects resolved markets, updates DB, and sends alerts for redemption.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import requests

from loguru import logger


class ResolutionTracker:
    """Track market resolutions and manage redemption alerts."""
    
    # Polymarket market states
    RESOLVED_STATES = ["resolved", "settled"]
    
    def __init__(self, db, config, pm_client=None):
        """Initialize tracker.
        
        Args:
            db: Database instance
            config: Config instance
            pm_client: Optional PolymarketClient for balance checks
        """
        self.db = db
        self.config = config
        self.pm_client = pm_client
        
        # Track which positions we've already alerted
        self._alerted_resolutions = set()
    
    async def check_resolutions(self) -> List[Dict]:
        """Check all open positions for resolutions.
        
        Returns:
            List of newly resolved positions with details
        """
        # Get open trades from DB
        trades = await self.db.get_open_trades_with_tokens()
        
        if not trades:
            return []
        
        resolved = []
        
        for trade in trades:
            try:
                result = await self._check_single_resolution(trade)
                if result:
                    resolved.append(result)
            except Exception as e:
                logger.error(f"Error checking resolution for {trade.get('bracket_title')}: {e}")
        
        return resolved
    
    async def _check_single_resolution(self, trade: Dict) -> Optional[Dict]:
        """Check if a single position's market has resolved.
        
        Args:
            trade: Trade dict from DB
            
        Returns:
            Resolution details if resolved, None otherwise
        """
        market_id = trade.get("market_id")
        trade_id = trade.get("trade_id")
        
        if not market_id:
            return None
        
        # Skip if already alerted
        if trade_id in self._alerted_resolutions:
            return None
        
        # Query Gamma API for market status
        try:
            url = f"https://gamma-api.polymarket.com/markets/{market_id}"
            resp = requests.get(url, timeout=10)
            
            if resp.status_code != 200:
                # Try alternative: search by condition ID
                return await self._check_via_search(trade)
            
            market = resp.json()
            
        except Exception as e:
            logger.debug(f"Gamma API error for {market_id}: {e}")
            return await self._check_via_search(trade)
        
        # Check if resolved
        is_closed = market.get("closed", False)
        resolved_at = market.get("resolutionTime") or market.get("endDate")
        
        if not is_closed:
            return None
        
        # Determine outcome
        outcome_prices = market.get("outcomePrices", "[]")
        if isinstance(outcome_prices, str):
            import json
            outcome_prices = json.loads(outcome_prices)
        
        # YES token = index 0, NO token = index 1
        # Price of 1.0 = winner, 0.0 = loser
        yes_price = float(outcome_prices[0]) if len(outcome_prices) > 0 else 0
        no_price = float(outcome_prices[1]) if len(outcome_prices) > 1 else 0
        
        direction = trade.get("direction", "")
        shares = trade.get("shares", 0)
        entry_price = trade.get("entry_price", 0)
        
        # Determine if we won
        if "NO" in direction:
            won = no_price > 0.5  # NO resolved to YES (price ~1.0)
            winning_payout = shares * 1.0 if won else 0
        else:
            won = yes_price > 0.5
            winning_payout = shares * 1.0 if won else 0
        
        # Calculate P&L
        entry_cost = shares * entry_price
        pnl = winning_payout - entry_cost if won else -entry_cost
        
        result = {
            "trade_id": trade_id,
            "market_id": market_id,
            "bracket_title": trade.get("bracket_title", "Unknown"),
            "direction": direction,
            "shares": shares,
            "entry_price": entry_price,
            "entry_cost": entry_cost,
            "resolved_at": resolved_at,
            "won": won,
            "payout": winning_payout,
            "pnl": pnl,
            "needs_redemption": won and shares > 0,
            "token_id": trade.get("clob_token_id"),
        }
        
        return result
    
    async def _check_via_search(self, trade: Dict) -> Optional[Dict]:
        """Check resolution via market search API.
        
        Fallback when direct market lookup fails.
        """
        bracket_title = trade.get("bracket_title", "")
        
        # Extract city and date from title
        # "Will the highest temperature in Toronto be 0°C on February 13?"
        try:
            url = "https://gamma-api.polymarket.com/markets"
            params = {
                "closed": "true",
                "limit": 100,
            }
            resp = requests.get(url, params=params, timeout=10)
            
            if resp.status_code != 200:
                return None
            
            markets = resp.json()
            
            # Find matching market
            for m in markets:
                if m.get("question", "") == bracket_title:
                    # Found it - process resolution
                    # (reuse logic from above)
                    pass
            
        except Exception as e:
            logger.debug(f"Search API error: {e}")
        
        return None
    
    async def update_resolved_positions(self, resolutions: List[Dict]) -> Dict:
        """Update database with resolution results.
        
        Args:
            resolutions: List of resolution dicts
            
        Returns:
            Summary dict with counts and totals
        """
        wins = 0
        losses = 0
        total_pnl = 0.0
        unredeemed_value = 0.0
        
        for r in resolutions:
            trade_id = r["trade_id"]
            
            # Update trade status in DB
            if r["won"]:
                await self.db.update_trade_resolved(
                    trade_id,
                    status="resolved_won",
                    pnl=r["pnl"],
                )
                wins += 1
                unredeemed_value += r["payout"]
            else:
                await self.db.update_trade_resolved(
                    trade_id,
                    status="resolved_lost",
                    pnl=r["pnl"],
                )
                losses += 1
            
            total_pnl += r["pnl"]
            
            # Mark as alerted
            self._alerted_resolutions.add(trade_id)
        
        return {
            "wins": wins,
            "losses": losses,
            "total_pnl": total_pnl,
            "unredeemed_value": unredeemed_value,
        }
    
    async def get_unredeemed_value(self) -> Tuple[float, List[Dict]]:
        """Get total unredeemed value from winning positions.
        
        Returns:
            Tuple of (total_value, list of unredeemed positions)
        """
        if not self.pm_client:
            return 0.0, []
        
        # Get resolved_won trades
        trades = await self.db.get_trades_by_status("resolved_won")
        
        unredeemed = []
        total = 0.0
        
        for trade in trades:
            token_id = trade.get("clob_token_id")
            if not token_id:
                continue
            
            # Check actual token balance on chain
            balance = await self.pm_client.get_token_balance(token_id)
            
            if balance > 0.01:  # Still has tokens
                value = balance * 1.0  # Winning tokens redeem at $1
                unredeemed.append({
                    "bracket_title": trade.get("bracket_title"),
                    "shares": balance,
                    "value": value,
                })
                total += value
        
        return total, unredeemed
    
    async def send_resolution_alert(self, resolutions: List[Dict], summary: Dict):
        """Send Discord alert for new resolutions.
        
        Args:
            resolutions: List of resolution dicts
            summary: Summary from update_resolved_positions
        """
        from ..monitoring import alerts
        
        webhook_url = self.config.get("monitoring.discord_webhook_live")
        if not webhook_url:
            return
        
        # Build message
        if summary["wins"] > 0 or summary["losses"] > 0:
            emoji = "🎉" if summary["wins"] > summary["losses"] else "📊"
            message = f"{emoji} **MARKETS RESOLVED**\n\n"
            
            for r in resolutions:
                status = "✅ WON" if r["won"] else "❌ LOST"
                title = r["bracket_title"][:50]
                
                message += f"{status} {title}\n"
                message += f"  Shares: {r['shares']:.2f} | P&L: ${r['pnl']:+.2f}\n"
                
                if r["needs_redemption"]:
                    message += f"  💰 **Needs redemption**: ${r['payout']:.2f}\n"
                
                message += "\n"
            
            message += f"**Summary**: {summary['wins']}W / {summary['losses']}L | P&L: ${summary['total_pnl']:+.2f}\n"
            
            if summary["unredeemed_value"] > 0:
                message += f"\n⚠️ **ACTION REQUIRED**: ${summary['unredeemed_value']:.2f} waiting to be claimed!\n"
                message += "→ https://polymarket.com/portfolio"
            
            await alerts.send_discord_alert(webhook_url, message)


async def run_resolution_check_loop(tracker: ResolutionTracker, interval: int = 300):
    """Run periodic resolution checks.
    
    Args:
        tracker: ResolutionTracker instance
        interval: Check interval in seconds (default 5 min)
    """
    logger.info(f"Resolution tracker started (interval: {interval}s)")
    
    while True:
        try:
            await asyncio.sleep(interval)
            
            # Check for resolutions
            resolutions = await tracker.check_resolutions()
            
            if resolutions:
                logger.info(f"Found {len(resolutions)} resolved position(s)")
                
                # Update DB
                summary = await tracker.update_resolved_positions(resolutions)
                
                # Send alert
                await tracker.send_resolution_alert(resolutions, summary)
            
        except Exception as e:
            logger.error(f"Error in resolution check: {e}")
