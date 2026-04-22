"""Live trading engine for weather algo.

Extends paper trading with real Polymarket execution.
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set

from loguru import logger

from ..core.config import Config
from ..core.database import Database
from ..core.models import ClosedPosition, Position, Trade
from ..data import polymarket_api, weather_api
from ..strategy import conservative_no, edge_calculator, position_sizer, shift_detector
from ..monitoring import alerts

from .paper_trade import PaperTradingEngine
from .polymarket_client import PolymarketClient, OrderResult, CLOB_AVAILABLE
from .order_manager import OrderManager, SpendingLedger
from .position_manager import PositionManager
from ..strategy import forecast_stop_loss
from ..strategy import wunderground_stop_loss
from ..utils.timezone import get_tz_offset_hours


class LiveTradingEngine(PaperTradingEngine):
    """Live trading engine - executes real trades on Polymarket.
    
    Inherits scanning and signal generation from PaperTradingEngine,
    but executes real orders via CLOB API.
    """

    def __init__(self, config: Config, db: Database):
        """Initialize live trading engine.
        
        Args:
            config: Configuration object
            db: Database instance
        """
        super().__init__(config, db)
        
        # Override with LIVE-SPECIFIC risk limits (separate from paper)
        self.max_exposure = config.get("live.max_exposure", 100.0)
        self.max_position = config.get("live.max_position", 25.0)
        self.bankroll = config.get("live.initial_bankroll", 100.0)
        
        # Forecast-based stop-loss (exit when P(bracket hits) > threshold)
        self.stop_loss_prob_threshold = config.get("live.stop_loss_prob_threshold", 0.25)
        
        # Wunderground stop-loss tracking (for adaptive monitoring)
        self._positions_at_risk = set()
        
        # CRITICAL: Guard against race condition in close_position
        # Prevents duplicate sell orders if both stop-loss systems trigger simultaneously
        self._closing_in_progress: set = set()
        
        # Stop-loss cooldown: {token_id: timestamp} - don't re-enter stopped-out markets
        self._sl_cooldown: Dict[str, float] = {}
        self._sl_cooldown_hours = 24  # Don't re-enter for 24 hours after SL
        
        # State persistence file for positions at risk
        self._risk_state_file = Path("data/positions_at_risk.json")
        
        logger.info(f"Live trading risk limits: max_exposure=${self.max_exposure}, max_position=${self.max_position}, stop_loss_prob={self.stop_loss_prob_threshold:.0%}")
        
        # Validate CLOB client availability
        if not CLOB_AVAILABLE:
            raise ImportError(
                "py-clob-client required for live trading. "
                "Run: pip install py-clob-client"
            )
        
        # Check pre-live gates
        self._check_live_gates()
        
        # Initialize Polymarket client
        self.pm_client = PolymarketClient()
        
        # Initialize position manager (API-first, chain is source of truth)
        self.position_manager = PositionManager(self.pm_client, db)
        
        # Initialize spending ledger with LIVE limits
        self.ledger = SpendingLedger(max_exposure=self.max_exposure)
        
        # Initialize order manager
        self.order_manager = OrderManager(
            client=self.pm_client,
            ledger=self.ledger,
        )
        
        # Trading state
        self.dry_run = os.getenv("DRY_RUN", "true").lower() == "true"
        # Skip first trade confirmation options:
        # - skip_first_trade_confirm=true: Skip entirely (fully automated)
        # - skip_first_trade_confirm=false: Use Discord confirmation when headless, terminal when TTY
        self.first_trade_confirmed = config.get("live.skip_first_trade_confirm", False)
        
        if self.dry_run:
            logger.warning("DRY RUN MODE - No real trades will be placed")
        else:
            logger.warning("LIVE MODE - Real trades will be placed!")
        
        logger.info("Live trading engine initialized")

    def _check_live_gates(self):
        """Check all gates before allowing live trading."""
        
        # Gate 1: Rounding verification
        if not self.config.get("live.rounding_verified", False):
            raise RuntimeError(
                "\n" + "="*60 + "\n"
                "LIVE MODE BLOCKED: Rounding rules not verified.\n"
                "="*60 + "\n"
                "Before going live, verify that Polymarket's rounding rules\n"
                "match our assumptions by checking 3-5 resolved weather markets.\n\n"
                "Once verified, set in config/settings.yaml:\n"
                "  live:\n"
                "    rounding_verified: true\n"
                + "="*60
            )
        
        logger.info("✅ Pre-live gate passed: rounding_verified=true")

    async def run(self):
        """Main entry point - run live trading engine."""
        logger.info("Starting live trading engine")

        # 2026-02-17: Load persisted stop-loss cooldown from disk
        self._load_sl_cooldown()

        # API-FIRST: Get positions from chain, not DB
        # Chain is source of truth - DB is only for historical records
        logger.info("Loading positions from chain (API-first architecture)...")
        positions = await self.position_manager.refresh_positions()
        
        # Sync spending ledger with actual exposure from chain
        actual_exposure = await self.position_manager.get_total_exposure()
        await self.ledger.sync_from_db(actual_exposure)
        logger.info(f"Actual exposure from chain: ${actual_exposure:.2f}")
        
        # Send startup status to Discord
        await self._send_startup_status(positions, actual_exposure)
        
        # Run forecast stop-loss check on startup
        await self._restore_and_check_positions_at_risk()

        # Run immediate scan on startup
        logger.info("Running initial market scan on startup...")
        try:
            await self._full_scan()
        except Exception as e:
            logger.error(f"Initial scan failed: {e}")

        # Start background tasks
        # NOTE: Stop-loss is FORECAST-BASED, not price-based
        # Exits when P(bracket hits) > 25% based on current forecast
        tasks = [
            asyncio.create_task(self._scheduled_scan_loop()),
            asyncio.create_task(self._resolution_check_loop()),
            asyncio.create_task(self._pnl_report_loop()),
            asyncio.create_task(self._position_sync_loop()),
            asyncio.create_task(self._forecast_stop_loss_loop()),
            asyncio.create_task(shift_detector.monitor_forecast_shifts(
                self.config, self.db,
                self.config.get("weather.shift_threshold", 2.0)
            )),
        ]
        
        # Wunderground stop-loss (disabled by default - forecast SL is more reliable)
        if self.config.get("wunderground.enabled", False):
            tasks.append(asyncio.create_task(self._wunderground_stop_loss_loop()))
            logger.info("Wunderground stop-loss ENABLED")
        else:
            logger.info("Wunderground stop-loss DISABLED (using forecast stop-loss only)")

        # Run forever
        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            logger.info("Shutting down live trading engine")
        except Exception as e:
            logger.error(f"Error in live trading engine: {e}")

    async def _refresh_bankroll(self):
        """Refresh bankroll from actual USDC wallet balance.

        Kelly criterion should use real available cash, not the stale
        initial_bankroll config value. Called before every scan so sizing
        stays accurate as positions open/close.

        Falls back to current self.bankroll on any error (safe degradation).
        """
        try:
            usdc_balance = await self.pm_client.get_usdc_balance()
            if usdc_balance > 0:
                old = self.bankroll
                self.bankroll = usdc_balance
                if abs(old - usdc_balance) > 0.01:
                    logger.info(
                        f"Bankroll refreshed: ${old:.2f} -> ${usdc_balance:.2f} (USDC balance)"
                    )
        except Exception as e:
            logger.warning(f"Failed to refresh bankroll from USDC balance: {e} — using ${self.bankroll:.2f}")

    async def _full_scan(self):
        """Override: refresh bankroll from wallet before each scan."""
        await self._refresh_bankroll()
        await super()._full_scan()

    async def _forecast_stop_loss_loop(self):
        """Monitor positions for forecast-based stop-loss.
        
        Exits positions when P(bracket hits) > threshold based on latest forecast.
        NOTE: First check happens on startup via _restore_and_check_positions_at_risk
        """
        check_interval = 600  # 10 minutes
        
        logger.info(
            f"Forecast stop-loss monitor started "
            f"(threshold: {self.stop_loss_prob_threshold:.0%}, interval: {check_interval}s)"
        )
        
        while True:
            try:
                # Sleep first since startup check already ran
                await asyncio.sleep(check_interval)
                await self._check_forecast_stop_losses()
            except Exception as e:
                logger.error(f"Error in forecast stop-loss check: {e}")

    async def _check_forecast_stop_losses(self):
        """Check all positions against forecast-based stop-loss.
        
        API-FIRST: Uses position_manager for current positions.
        """
        # Get positions from chain (source of truth)
        positions = self.position_manager.get_cached_positions()
        
        if not positions:
            logger.debug("No positions to check for forecast stop-loss")
            return
        
        logger.debug(f"Checking {len(positions)} positions for forecast stop-loss...")

        # Hard price-based stop-loss floor
        price_floor = self.config.get("trading.stop_loss_price", 0.55)

        for pos in positions:
            try:
                # Hard price stop-loss: exit if NO position price drops below floor
                if pos.current_price is not None and pos.direction and "NO" in str(pos.direction):
                    if pos.current_price < price_floor:
                        logger.warning(
                            f"🛑 PRICE STOP-LOSS: {pos.bracket_title}\n"
                            f"   NO price ${pos.current_price:.2f} < ${price_floor:.2f} floor"
                        )
                        await self._close_position_by_token(
                            pos.token_id,
                            pos.shares,
                            pos.bracket_title,
                            reason=f"price_stop_loss (NO=${pos.current_price:.2f} < ${price_floor:.2f})"
                        )
                        continue

                # Build position dict for forecast_stop_loss module
                pos_data = {
                    "bracket_title": pos.bracket_title,
                    "direction": pos.direction,
                    "trade_id": pos.trade_id,
                    "clob_token_id": pos.token_id,
                    "shares": pos.shares,
                }

                should_exit, prob, reason = await forecast_stop_loss.check_position_stop_loss(
                    pos_data, self.config, self.stop_loss_prob_threshold
                )
                
                if should_exit:
                    logger.warning(
                        f"🛑 FORECAST STOP-LOSS: {pos.bracket_title}\n"
                        f"   {reason}"
                    )
                    
                    # Close position using API
                    await self._close_position_by_token(
                        pos.token_id,
                        pos.shares,
                        pos.bracket_title,
                        reason=f"forecast_stop_loss (P={prob:.0%})"
                    )
                else:
                    logger.debug(
                        f"  {pos.bracket_title}: P={prob:.1%} < {self.stop_loss_prob_threshold:.0%} ✓"
                    )
                    
            except Exception as e:
                logger.error(f"Error checking position {pos.bracket_title}: {e}")

    async def _wunderground_stop_loss_loop(self):
        """Monitor positions against Wunderground LIVE temperatures.
        
        This catches forecast errors in real-time by checking actual current 
        temperatures from Wunderground (the resolution source).
        
        Adaptive monitoring:
        - Normal: Check every 30 minutes
        - When approaching bracket: Check every 2.5 minutes
        """
        normal_interval = 1800  # 30 minutes
        urgent_interval = 150   # 2.5 minutes when approaching
        buffer_c = 1.5  # Alert when within 1.5C of bracket
        
        self._positions_at_risk = set()  # Track positions needing urgent monitoring
        
        logger.info(
            f"Wunderground stop-loss monitor started "
            f"(normal: {normal_interval}s, urgent: {urgent_interval}s, buffer: {buffer_c}C)"
        )
        
        while True:
            try:
                # Use urgent interval if any positions are at risk
                interval = urgent_interval if self._positions_at_risk else normal_interval
                await asyncio.sleep(interval)
                await self._check_wunderground_stop_losses(buffer_c)
            except Exception as e:
                logger.error(f"Error in Wunderground stop-loss check: {e}")

    def _get_time_aware_buffer(self, city: str) -> float:
        """Get time-aware buffer based on local time in the city.
        
        Morning temps can still rise significantly, so we need larger buffer.
        Evening temps are falling, so smaller buffer is OK.
        
        Returns buffer in Celsius.
        """
        from datetime import datetime, timezone
        import pytz
        
        # City timezone mapping
        city_timezones = {
            'new_york': 'America/New_York',
            'chicago': 'America/Chicago',
            'los_angeles': 'America/Los_Angeles',
            'miami': 'America/New_York',
            'seattle': 'America/Los_Angeles',
            'dallas': 'America/Chicago',
            'atlanta': 'America/New_York',
            'denver': 'America/Denver',
            'boston': 'America/New_York',
            'phoenix': 'America/Phoenix',
            'toronto': 'America/Toronto',
            'london': 'Europe/London',
            'seoul': 'Asia/Seoul',
            'buenos_aires': 'America/Argentina/Buenos_Aires',
            'ankara': 'Europe/Istanbul',
            'wellington': 'Pacific/Auckland',
        }
        
        try:
            tz_name = city_timezones.get(city.lower().replace(' ', '_'), 'UTC')
            tz = pytz.timezone(tz_name)
            local_time = datetime.now(tz)
            hour = local_time.hour
            
            # Time-aware buffer:
            # Before 2pm: 2.5°C (temps still rising toward daily high)
            # 2-5pm: 1.5°C (near daily high)
            # After 5pm: 1.0°C (temps falling)
            if hour < 14:
                return 2.5
            elif hour < 17:
                return 1.5
            else:
                return 1.0
        except Exception as e:
            logger.debug(f"Could not determine timezone for {city}: {e}, using default buffer")
            return 1.5  # Default fallback

    async def _check_wunderground_stop_losses(self, buffer_c: float = 1.5):
        """Check positions against current Wunderground temperatures.
        
        Uses time-aware buffer: larger in morning (temps rising), smaller in evening.
        Updates self._positions_at_risk to enable urgent monitoring when approaching.
        """
        if not self.open_positions:
            self._positions_at_risk = set()
            return
        
        positions = await self.db.get_open_trades_with_tokens()
        if not positions:
            self._positions_at_risk = set()
            return
        
        # Check if we're in urgent mode
        is_urgent = bool(self._positions_at_risk)
        mode_str = "URGENT" if is_urgent else "normal"
        logger.info(f"Wunderground check ({mode_str}): {len(positions)} positions...")
        
        async def alert_callback(pos, reason):
            """Send Discord alert when position at risk."""
            trade_id = pos.get('trade_id')
            # Only alert once per position (when first detected)
            if trade_id not in self._positions_at_risk:
                await alerts.send_alert(
                    self.config,
                    f"⚠️ WUNDERGROUND WARNING: Position approaching bracket!\n"
                    f"{pos.get('bracket_title', 'unknown')[:60]}\n"
                    f"{reason}\n"
                    f"Switching to urgent monitoring (every 2.5 min)",
                    is_live=True
                )
        
        async def exit_callback(pos, reason):
            """Exit position immediately."""
            await alerts.send_alert(
                self.config,
                f"🛑 WUNDERGROUND EXIT: Current temp has hit bracket!\n"
                f"{pos.get('bracket_title', 'unknown')[:60]}\n"
                f"{reason}",
                is_live=True
            )
            # Find and close the position
            for position in self.open_positions:
                if position.trade.trade_id == pos['trade_id']:
                    await self._close_position_live(position, reason=f"wunderground_stop_loss")
                    break
        
        results = await wunderground_stop_loss.check_all_positions_vs_wunderground(
            positions,
            buffer_c=buffer_c,  # Fallback if buffer_func fails
            alert_callback=alert_callback,
            exit_callback=exit_callback,
            buffer_func=self._get_time_aware_buffer,  # Time-aware: larger in AM, smaller in PM
        )
        
        # Update positions at risk for adaptive monitoring
        new_at_risk = set()
        for r in results:
            if r.get('at_risk'):
                trade_id = r.get('position', {}).get('trade_id')
                if trade_id:
                    new_at_risk.add(trade_id)
        
        # Log state changes
        if new_at_risk and not self._positions_at_risk:
            logger.warning(f"WUNDERGROUND: Positions at risk! Switching to URGENT monitoring (every 2.5 min)")
        elif not new_at_risk and self._positions_at_risk:
            logger.info(f"WUNDERGROUND: All positions safe. Returning to normal monitoring (every 30 min)")
        
        self._positions_at_risk = new_at_risk
        
        # Persist state for crash recovery
        self._persist_positions_at_risk()
        
        at_risk_count = len(new_at_risk)
        if at_risk_count > 0:
            logger.warning(f"WUNDERGROUND: {at_risk_count}/{len(results)} positions AT RISK!")
        else:
            logger.info(f"WUNDERGROUND: All {len(results)} positions safe")

    async def _restore_and_check_positions_at_risk(self):
        """Restore positions_at_risk from disk and run immediate stop-loss check.
        
        CRITICAL: This prevents 30-minute gaps after restart. If the bot crashed
        while positions were approaching their brackets, we need to resume urgent
        monitoring immediately.
        """
        # Try to load persisted state
        if self._risk_state_file.exists():
            try:
                data = json.loads(self._risk_state_file.read_text())
                self._positions_at_risk = set(data.get("trade_ids", []))
                logger.info(f"Restored {len(self._positions_at_risk)} positions at risk from disk")
            except Exception as e:
                logger.warning(f"Failed to load risk state file: {e}")
                self._positions_at_risk = set()
        
        # DISABLED: Wunderground SL removed - too many false positives
        # Run forecast stop-loss check only
        logger.info("Running immediate forecast stop-loss check on startup...")
        try:
            await self._check_forecast_stop_losses()
        except Exception as e:
            logger.error(f"Startup forecast check failed: {e}")

    def _persist_positions_at_risk(self):
        """Persist positions_at_risk to disk for crash recovery."""
        try:
            self._risk_state_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "trade_ids": list(self._positions_at_risk),
                "updated_at": datetime.utcnow().isoformat(),
            }
            self._risk_state_file.write_text(json.dumps(data, indent=2))
        except Exception as e:
            logger.warning(f"Failed to persist risk state: {e}")

    async def _send_startup_status(self, positions, exposure: float):
        """Send startup portfolio status to Discord.
        
        2026-02-18: Added per Divine's request.
        """
        webhook_url = self.config.get("monitoring.discord_webhook_live")
        if not webhook_url:
            logger.warning("No live webhook configured, skipping startup status")
            return
        
        try:
            # Get cash balance
            try:
                cash = await self.pm_client.get_usdc_balance()
            except Exception as e:
                logger.warning(f"Failed to get USDC balance: {e}")
                cash = 0.0
            
            # Calculate totals from Data API positions (only active, non-resolved)
            total_cost = 0.0
            total_value = 0.0
            
            for p in positions:
                # Skip resolved positions (current_value = 0)
                if p.current_value is not None and p.current_value < 0.01:
                    continue
                if p.current_price is not None and p.current_price < 0.01:
                    continue
                    
                if p.entry_cost:
                    total_cost += p.entry_cost
                if p.current_value:
                    total_value += p.current_value
                elif p.shares and p.current_price:
                    total_value += p.shares * p.current_price
            
            # Portfolio stats
            total_portfolio = cash + total_value
            unrealized_pnl = total_value - total_cost
            realized_pnl = await self.get_total_pnl()
            total_pnl = realized_pnl + unrealized_pnl
            
            # Win rate from closed positions
            closed_count = len(self.closed_positions)
            wins = sum(1 for p in self.closed_positions if p.realized_pnl > 0)
            win_rate = (wins / closed_count * 100) if closed_count > 0 else 0
            
            # Format message header
            message = f"**🚀 BOT STARTED** ({datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC)\n\n"
            
            # Position table
            message += "```\n"
            message += "📊 Open Positions\n"
            message += f"{'Market':<20}| {'Temp':<10}| {'Side':<4}| {'Entry':<7}| {'Current':<7}| {'Cost':<6}| {'Value':<7}| P&L\n"
            message += "-" * 90 + "\n"
            
            # Filter out resolved positions (current_value = 0 or current_price = 0)
            active_positions = [p for p in positions if (p.current_value and p.current_value > 0.01) or (p.current_price and p.current_price > 0.01)]
            
            for p in active_positions:
                # Parse title: "Will the highest temperature in X be Y on February Z?"
                title = p.bracket_title or "Unknown"
                
                # Extract city and date
                city = "Unknown"
                temp = ""
                date_num = ""
                
                if " in " in title and " be " in title:
                    city_part = title.split(" in ")[1].split(" be ")[0].strip()
                    city = city_part[:15]  # Truncate city name
                    
                    temp_part = title.split(" be ")[1].split(" on ")[0].strip()
                    
                    # Parse temperature - convert "between X-Y°F" to "X-Y°F"
                    if "between " in temp_part:
                        temp = temp_part.replace("between ", "")[:10]
                    elif " or " in temp_part:
                        # "X°C or higher" -> ">=X°C"
                        temp = temp_part.replace(" or higher", "+").replace(" or lower", "-")[:10]
                    else:
                        temp = temp_part[:10]
                    
                    if " on " in title:
                        date_part = title.split(" on ")[-1].rstrip("?").strip()
                        # Extract day number
                        parts = date_part.split()
                        if len(parts) >= 2:
                            date_num = parts[-1]  # Get last part (day number)
                
                market_name = f"{city} {date_num}"
                side = "NO" if p.direction and "NO" in p.direction else "YES"
                
                entry = p.entry_price or 0
                current = p.current_price or entry
                cost = p.entry_cost or 0
                value = p.current_value or 0
                pnl = value - cost
                pnl_pct = (pnl / cost * 100) if cost > 0 else 0
                
                pnl_str = f"${pnl:+.2f} ({pnl_pct:+.0f}%)"
                
                message += f"{market_name:<20}| {temp:<10}| {side:<4}| ${entry:<6.2f}| ${current:<6.2f}| ${cost:<5.2f}| ${value:<6.2f}| {pnl_str}\n"
            
            message += "\n"
            message += f"Total: Cost ${total_cost:.2f} | Value ${total_value:.2f} | P&L ${unrealized_pnl:+.2f}\n"
            message += f"Cash: ${cash:.2f} | Portfolio: ${total_portfolio:.2f}\n"
            message += f"Positions: {len(active_positions)} | Exposure: ${total_cost:.2f} / ${self.max_exposure:.2f} | Win Rate: {win_rate:.0f}%\n"
            message += "```"
            
            await alerts.send_discord_alert(webhook_url, message)
            logger.info("Sent startup status to Discord")
            
        except Exception as e:
            logger.error(f"Failed to send startup status: {e}")

    def _persist_sl_cooldown(self):
        """Persist stop-loss cooldown to disk for crash recovery.

        2026-02-17: Added to prevent re-entering stopped-out markets after restart.
        """
        try:
            cooldown_file = Path("data/sl_cooldown.json")
            cooldown_file.parent.mkdir(parents=True, exist_ok=True)
            cooldown_file.write_text(json.dumps(self._sl_cooldown, indent=2))
            logger.debug(f"Persisted {len(self._sl_cooldown)} SL cooldown entries")
        except Exception as e:
            logger.warning(f"Failed to persist SL cooldown: {e}")

    def _load_sl_cooldown(self):
        """Load stop-loss cooldown from disk on startup.

        2026-02-17: Added to prevent re-entering stopped-out markets after restart.
        """
        import time
        cooldown_file = Path("data/sl_cooldown.json")
        if cooldown_file.exists():
            try:
                self._sl_cooldown = json.loads(cooldown_file.read_text())
                # Clean up expired entries
                current_time = time.time()
                expired = [
                    token_id for token_id, sl_time in self._sl_cooldown.items()
                    if (current_time - sl_time) / 3600 >= self._sl_cooldown_hours
                ]
                for token_id in expired:
                    del self._sl_cooldown[token_id]
                if expired:
                    self._persist_sl_cooldown()
                logger.info(f"Loaded {len(self._sl_cooldown)} active SL cooldown entries from disk")
            except Exception as e:
                logger.warning(f"Failed to load SL cooldown: {e}")
                self._sl_cooldown = {}
        else:
            self._sl_cooldown = {}

    async def _position_sync_loop(self):
        """Periodically sync positions with chain."""
        sync_interval = 3600  # 1 hour
        
        logger.info(f"Position sync loop started (interval: {sync_interval}s)")
        
        while True:
            try:
                await asyncio.sleep(sync_interval)
                await self._sync_positions_from_chain()
            except Exception as e:
                logger.error(f"Error in position sync: {e}")

    async def _sync_positions_from_chain(self):
        """Sync local DB with actual Polymarket positions.
        
        Chain is source of truth for live trading.
        """
        logger.info("Syncing positions with chain...")
        
        try:
            # Get all token IDs from DB
            token_ids = await self.db.get_all_token_ids()
            
            if not token_ids:
                logger.info("No token positions to sync")
                return
            
            # Query actual balances
            actual_balances = await self.pm_client.get_positions_by_tokens(token_ids)
            
            # Compare with DB
            db_trades = await self.db.get_open_trades_with_tokens()
            
            mismatches = []
            for trade in db_trades:
                token_id = trade.get("clob_token_id")
                db_shares = trade.get("shares", 0)
                actual_shares = actual_balances.get(token_id, 0)
                
                if abs(db_shares - actual_shares) > 0.01:  # Allow small rounding
                    mismatches.append({
                        "trade_id": trade["trade_id"],
                        "bracket_title": trade["bracket_title"],
                        "db_shares": db_shares,
                        "actual_shares": actual_shares,
                    })
            
            if mismatches:
                logger.info(f"Found {len(mismatches)} position mismatches - auto-correcting...")
                
                # Auto-correct DB to match chain (chain is source of truth)
                for m in mismatches:
                    actual = m['actual_shares']
                    
                    if actual < 0.01 and m['db_shares'] > 0.01:
                        # Position resolved (chain shows 0, DB shows shares)
                        # Assume loss since tokens are gone (could query actual resolution)
                        logger.warning(
                            f"  RESOLVED: {m['bracket_title'][:50]}: "
                            f"DB {m['db_shares']:.2f} -> Chain 0 (marking as resolved)"
                        )
                        await self.db.update_trade_shares(m["trade_id"], 0)
                        await self.db.update_trade_resolved(
                            m["trade_id"], 
                            "resolved_chain_sync",
                            pnl=0.0  # Unknown P&L, just cleanup
                        )
                        
                        # CRITICAL: Also remove from in-memory open_positions list
                        # This ensures P&L reports don't show stale positions
                        for pos in self.open_positions[:]:
                            if pos.trade.trade_id == m["trade_id"]:
                                self.open_positions.remove(pos)
                                logger.info(f"  Removed from open_positions: {m['trade_id'][:8]}...")
                                break
                    else:
                        logger.info(
                            f"  Adjusting {m['bracket_title'][:50]}: "
                            f"DB {m['db_shares']:.2f} -> Chain {actual:.2f}"
                        )
                        await self.db.update_trade_shares(m["trade_id"], actual)
                
                # Brief Discord alert
                webhook_url = self.config.get("monitoring.discord_webhook_live")
                if webhook_url:
                    msg = f"🔄 **Position sync**: {len(mismatches)} mismatch(es) auto-corrected to match chain"
                    await alerts.send_discord_alert(webhook_url, msg)
                
                logger.info("✅ Positions corrected to match chain")
            else:
                logger.info("✅ All positions in sync with chain")
                
        except Exception as e:
            logger.error(f"Position sync failed: {e}")

    async def _resolution_check_loop(self):
        """Check for market resolutions using chain-based detection.
        
        Overrides paper trading's price-based detection.
        Chain-based is more reliable for live trading because:
        1. Tokens disappear when redeemed (even auto-redeemed by Polymarket)
        2. Order books become empty when markets close
        """
        check_interval = self.config.get("schedule.resolution_check_interval", 1800)  # 30 min
        
        logger.info(f"Resolution check loop started (chain-based, interval: {check_interval}s)")
        
        while True:
            try:
                await asyncio.sleep(check_interval)
                await self._check_chain_resolutions()
            except Exception as e:
                logger.error(f"Error in resolution check: {e}")

    async def _check_chain_resolutions(self):
        """Check positions for resolution by comparing DB shares to chain balances.
        
        If DB shows shares but chain shows 0, position was resolved (redeemed or lost).
        """
        trades = await self.db.get_open_trades_with_tokens()
        
        if not trades:
            return
        
        logger.debug(f"Checking {len(trades)} positions for resolution...")
        
        updates = []
        
        for trade in trades:
            trade_id = trade.get("trade_id")
            token_id = trade.get("clob_token_id")
            db_shares = trade.get("shares", 0) or 0
            entry_price = trade.get("entry_price", 0) or 0
            title = trade.get("bracket_title", "Unknown")
            
            if not token_id or db_shares < 0.01:
                continue

            # Check chain balance
            # 2026-02-17: Handle None return (API error) - skip position to avoid false resolution
            chain_balance = await self.pm_client.get_token_balance(token_id)

            if chain_balance is None:
                logger.warning(f"Could not get chain balance for {title[:40]} - skipping resolution check")
                continue

            if chain_balance < 0.01 and db_shares > 0.01:
                # Tokens gone - position resolved
                entry_cost = db_shares * entry_price
                direction = trade.get("direction", "")
                market_id = trade.get("market_id")

                # 2026-02-17: Use API to determine win/loss instead of heuristics
                # First try to get actual resolution status from CLOB API
                resolution = await polymarket_api.get_market_resolution(market_id)

                if resolution and resolution.get('resolved'):
                    # Market is confirmed resolved - use API result
                    yes_won = resolution.get('yes_won')
                    if yes_won is not None:
                        # Determine if our position won based on direction
                        we_won = (direction == 'BUY_YES' and yes_won) or (direction == 'BUY_NO' and not yes_won)
                        if we_won:
                            pnl = db_shares * 1.0 - entry_cost  # Payout - cost
                            new_status = "redeemed"
                            logger.info(f"RESOLVED (WON via API): {title[:50]} | P&L: ${pnl:+.2f}")
                        else:
                            pnl = -entry_cost
                            new_status = "resolved_lost"
                            logger.info(f"RESOLVED (LOST via API): {title[:50]} | P&L: ${pnl:+.2f}")
                    else:
                        # Resolution known but winner not determined - use fallback
                        logger.warning(f"Market {market_id} resolved but winner unknown, using fallback")
                        pnl = 0.0
                        new_status = "resolved_chain_sync"
                else:
                    # API didn't return resolution - fall back to date-based heuristic
                    import re

                    is_past_date = False
                    market_date_str = None

                    # Extract date from title (e.g., "February 15")
                    date_match = re.search(r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})', title)
                    if date_match:
                        month_name = date_match.group(1)
                        day = int(date_match.group(2))
                        year = datetime.utcnow().year

                        months = {"January": 1, "February": 2, "March": 3, "April": 4,
                                  "May": 5, "June": 6, "July": 7, "August": 8,
                                  "September": 9, "October": 10, "November": 11, "December": 12}
                        month_num = months.get(month_name, 0)

                        if month_num:
                            from datetime import date
                            try:
                                market_date = date(year, month_num, day)
                                market_date_str = f"{month_name} {day}"
                                
                                # Use LOCAL time for the city to determine if past
                                # Parse city from title and get its timezone
                                from ..utils.timezone import is_local_past
                                from ..core.config import get_config
                                config = get_config()
                                cities = config.get_all_cities()
                                
                                # Try to find the city in the title
                                city_lon = 0  # Default to UTC if city not found
                                title_lower = title.lower()
                                for city_name, city_cfg in cities.items():
                                    if city_name.replace('_', ' ') in title_lower or city_cfg.get('name', '').lower() in title_lower:
                                        city_lon = city_cfg.get('lon', 0)
                                        break
                                
                                is_past_date = is_local_past(market_date, city_lon)
                            except ValueError:
                                pass

                    if is_past_date:
                        # Market date has passed - assume WON for NO positions (most common outcome)
                        pnl = db_shares * 1.0 - entry_cost
                        new_status = "redeemed"
                        logger.info(f"RESOLVED (WON, date heuristic): {title[:50]} [{market_date_str}] | P&L: ${pnl:+.2f}")
                    else:
                        # Chain shows 0 but market not yet past - suspicious
                        logger.warning(
                            f"CHAIN MISMATCH: {title[:50]} - DB has {db_shares:.2f} shares but chain shows 0. "
                            f"Market date not past yet, skipping resolution."
                        )
                        continue

                updates.append({
                    "trade_id": trade_id,
                    "title": title,
                    "shares": db_shares,
                    "status": new_status,
                    "pnl": pnl,
                })
        
        # Apply updates
        if updates:
            logger.info(f"Updating {len(updates)} resolved position(s)")
            
            total_pnl = 0.0
            wins = []
            losses = []
            
            for u in updates:
                await self.db.update_trade_resolved(u["trade_id"], u["status"], u["pnl"])
                total_pnl += u["pnl"]

                # Record forecast vs actual for accuracy tracking
                try:
                    await self._record_forecast_accuracy(u["title"])
                except Exception as e:
                    logger.debug(f"Forecast accuracy recording failed for {u['title'][:40]}: {e}")

                if u["status"] in ("redeemed", "resolved_won"):
                    wins.append(u)
                elif u["status"] == "resolved_lost":
                    losses.append(u)
                
                # Remove from open_positions list
                for pos in self.open_positions[:]:
                    if pos.trade.trade_id == u["trade_id"]:
                        self.open_positions.remove(pos)
                        break
            
            # Send Discord alert
            webhook_url = self.config.get("monitoring.discord_webhook_live")
            if webhook_url:
                message = "🎲 **MARKETS RESOLVED**\n\n"
                
                if wins:
                    message += f"✅ **{len(wins)} WON**\n"
                    for w in wins:
                        message += f"  • {w['title'][:45]}... | P&L: ${w['pnl']:+.2f}\n"
                
                if losses:
                    message += f"\n❌ **{len(losses)} LOST**\n"
                    for l in losses:
                        message += f"  • {l['title'][:45]}... | P&L: ${l['pnl']:+.2f}\n"
                
                message += f"\n**Total P&L**: ${total_pnl:+.2f}"
                
                try:
                    usdc = await self.pm_client.get_usdc_balance()
                    message += f"\n**Cash**: ${usdc:.2f}"
                except:
                    pass
                
                await alerts.send_discord_alert(webhook_url, message)

    async def _record_forecast_accuracy(self, bracket_title: str):
        """Record forecast vs actual temperature for a resolved market.

        Parses city and target date from the bracket title, looks up the most
        recent forecast, fetches the actual temp, and inserts a record into the
        forecast_vs_actual table.  Failures are logged but never block resolution.
        """
        from ..strategy.forecast_stop_loss import parse_bracket_range, parse_target_date
        from ..data.wunderground import get_actual_temp_with_fallback

        # Parse city and date from bracket title
        _, _, city, _, _ = parse_bracket_range(bracket_title)
        if not city:
            logger.debug(f"Could not parse city from '{bracket_title[:50]}' for accuracy tracking")
            return

        target_date = parse_target_date(bracket_title)
        if not target_date:
            logger.debug(f"Could not parse date from '{bracket_title[:50]}' for accuracy tracking")
            return

        # Look up most recent forecast for this city+date
        city_key = city.lower().replace(" ", "_").replace("-", "_")
        forecasts = await self.db.get_recent_forecasts(city_key, hours=72)
        if not forecasts:
            logger.debug(f"No recent forecasts found for {city_key} — skipping accuracy record")
            return

        # Find forecast closest to the target date
        forecast_temp = forecasts[0].get("high_temp_c") or forecasts[0].get("forecast_temp_c")
        forecast_source = forecasts[0].get("source", "unknown")
        if forecast_temp is None:
            logger.debug(f"Forecast for {city_key} has no temperature — skipping accuracy record")
            return

        # Fetch actual temperature
        from ..core.config import get_config
        config = get_config()
        city_config = config.get_city(city_key)
        if not city_config:
            logger.debug(f"No city config for {city_key} — skipping accuracy record")
            return

        actual_temp = await get_actual_temp_with_fallback(city_key, city_config, target_date)
        if actual_temp is None:
            logger.debug(f"Could not fetch actual temp for {city_key} on {target_date.date()} — skipping")
            return

        # Record it
        await self.db.insert_forecast_vs_actual(
            city_key, target_date, forecast_temp, actual_temp, forecast_source
        )
        error = actual_temp - forecast_temp
        logger.info(
            f"ACCURACY: {city_key} {target_date.date()} | "
            f"forecast={forecast_temp:.1f}°C actual={actual_temp:.1f}°C error={error:+.1f}°C"
        )

    async def _execute_signals(self, signals: List):
        """Execute live trades for signals.

        Overrides paper trading's simulate method.
        API-FIRST: Use chain for position checks, not DB.
        """
        # CRITICAL FIX 2026-02-18: ALWAYS refresh from chain before executing
        # This prevents duplicate trades when cache is stale from previous scan
        logger.info("Refreshing positions from chain before execution...")
        await self.position_manager.refresh_positions()
        
        # API-FIRST: Get current exposure from chain (now fresh)
        current_exposure = await self.position_manager.get_total_exposure()
        
        # Sync ledger
        await self.ledger.sync_from_db(current_exposure)
        
        # Check if max exposure reached
        if current_exposure >= self.max_exposure:
            logger.warning(f"⚠️ MAX EXPOSURE REACHED: ${current_exposure:.2f} >= ${self.max_exposure:.2f}")
            logger.warning("Sitting out of new trades. Monitoring positions for resolution only.")
            return
        
        available_exposure = self.max_exposure - current_exposure
        logger.info(f"Current exposure: ${current_exposure:.2f} / ${self.max_exposure:.2f} (${available_exposure:.2f} available)")
        
        # Get existing positions (now fresh from chain refresh above)
        positions = self.position_manager.get_cached_positions()
        existing_bracket_ids = {p.bracket_id for p in positions if p.bracket_id}

        # Load blacklist and whitelists
        blacklisted_cities = set(self.config.get("blacklist.cities", []))
        two_day_whitelist = set(self.config.get("whitelists.two_day", []))
        one_day_whitelist = set(self.config.get("whitelists.one_day", []))

        # All known cities (union of whitelists for city extraction)
        all_known_cities = two_day_whitelist | one_day_whitelist | blacklisted_cities

        # Build per-city-per-date exposure map from existing positions
        # Use chain positions (source of truth) with city extraction from bracket titles
        city_date_exposure = {}
        for p in positions:
            if not p.bracket_title:
                continue
            p_title = p.bracket_title.lower()
            p_city = None
            for c in all_known_cities:
                if c.replace('_', ' ') in p_title:
                    p_city = c
                    break
            if p_city:
                cost = float(p.entry_cost or 0)
                # Key by city only — each scan cycle targets specific dates,
                # so same-city positions are overwhelmingly same-date
                city_date_exposure[p_city] = city_date_exposure.get(p_city, 0) + cost
        
        # Load city configs for timezone lookup (from cities.yaml, not settings.yaml)
        city_configs = self.config.get_all_cities()
        
        for signal in signals:
            try:
                # Extract city from bracket_title
                signal_city = None
                title_lower = signal.bracket_title.lower()
                for city in all_known_cities:
                    city_name = city.replace('_', ' ')
                    if city_name in title_lower:
                        signal_city = city
                        break
                
                # CRITICAL: Skip blacklisted cities
                if signal_city and signal_city in blacklisted_cities:
                    logger.debug(f"Skipping {signal.bracket_title} - city '{signal_city}' is blacklisted")
                    continue
                
                # Skip if city couldn't be extracted (safety: only trade known cities)
                if signal_city is None:
                    logger.warning(f"Skipping {signal.bracket_title} - could not extract city from title")
                    continue
                
                # LEAD TIME WHITELIST FILTERING (using local time)
                # Get city longitude for timezone calculation
                city_config = city_configs.get(signal_city, {})
                city_lon = city_config.get("lon", 0)  # Default to UTC if not found
                tz_offset = get_tz_offset_hours(city_lon)
                
                # Calculate lead time (hours until market resolves in LOCAL time)
                # Markets resolve at end of local day (~23:59 local time)
                target_date = signal.forecast.target_date
                now_utc = datetime.utcnow()
                
                # End of target_date in local time = midnight local = midnight UTC - tz_offset
                # e.g., Seoul (tz_offset=+8): local midnight = UTC 16:00 previous day
                local_end_of_day_utc = datetime.combine(target_date, datetime.min.time()) + timedelta(days=1) - timedelta(hours=tz_offset)
                lead_time_hours = (local_end_of_day_utc - now_utc).total_seconds() / 3600
                
                if lead_time_hours > 24:
                    # 2-day window: only trade cities in two_day whitelist
                    if signal_city not in two_day_whitelist:
                        logger.debug(
                            f"Skipping {signal.bracket_title} - city '{signal_city}' not in 2-day whitelist "
                            f"(lead time: {lead_time_hours:.1f}h)"
                        )
                        continue
                else:
                    # 1-day window: only trade cities in one_day whitelist
                    if signal_city not in one_day_whitelist:
                        logger.debug(
                            f"Skipping {signal.bracket_title} - city '{signal_city}' not in 1-day whitelist "
                            f"(lead time: {lead_time_hours:.1f}h)"
                        )
                        continue
                
                # Log successful whitelist pass
                whitelist_type = "2-day" if lead_time_hours > 24 else "1-day"
                logger.info(f"✅ {signal_city} passed {whitelist_type} whitelist (lead: {lead_time_hours:.1f}h, tz: UTC{tz_offset:+d})")
                
                # Check SL cooldown - don't re-enter markets that were stopped out recently
                import time
                # Handle direction as string or enum
                direction_str = signal.direction.name if hasattr(signal.direction, 'name') else str(signal.direction)
                token_id = signal.no_token_id if direction_str == "BUY_NO" else signal.yes_token_id
                if token_id and token_id in self._sl_cooldown:
                    sl_time = self._sl_cooldown[token_id]
                    hours_since_sl = (time.time() - sl_time) / 3600
                    if hours_since_sl < self._sl_cooldown_hours:
                        logger.warning(
                            f"Skipping {signal.bracket_title} - in SL cooldown "
                            f"({hours_since_sl:.1f}h / {self._sl_cooldown_hours}h)"
                        )
                        continue
                    else:
                        # Cooldown expired, remove from dict
                        del self._sl_cooldown[token_id]
                
                # Skip if we already have a position
                if signal.bracket_id in existing_bracket_ids:
                    logger.debug(f"Skipping {signal.bracket_title} - already have position")
                    continue
                
                # Re-check exposure limit using local tracked value (more accurate)
                if current_exposure >= self.max_exposure:
                    logger.warning(f"Max exposure reached during execution (${current_exposure:.2f} >= ${self.max_exposure:.2f}), stopping.")
                    break
                
                # Per-city exposure cap (keyed by city across all dates — conservative)
                cd_exp = city_date_exposure.get(signal_city, 0)
                cd_remaining = max(0, self.max_city_date_exposure - cd_exp)
                if cd_remaining <= 0:
                    logger.info(f"Skipping {signal.bracket_title} - city cap reached (${cd_exp:.2f} >= ${self.max_city_date_exposure:.0f})")
                    continue

                # Size position (in USD)
                usd_size = position_sizer.size_position(
                    signal, self.bankroll, current_exposure,
                    self.kelly_multiplier, self.max_position,
                    self.max_exposure, self.max_bankroll_pct
                )
                # Clamp to remaining city budget
                if usd_size > cd_remaining:
                    logger.info(f"Clamping {signal.bracket_title} from ${usd_size:.2f} to ${cd_remaining:.2f} (city cap)")
                    usd_size = cd_remaining

                if usd_size > 0:
                    await self._execute_trade(signal, usd_size)
                    current_exposure += usd_size
                    city_date_exposure[signal_city] = cd_exp + usd_size
                    existing_bracket_ids.add(signal.bracket_id)
                    
                    # Rate limit protection: 2 second delay between orders
                    await asyncio.sleep(2)

            except Exception as e:
                logger.error(f"Error executing signal: {e}")
                continue

    async def _execute_trade(self, signal, usd_size: float):
        """Execute a real trade on Polymarket.
        
        Args:
            signal: Trading signal
            usd_size: Position size in USD
        """
        # Determine which token to buy
        if signal.direction == "BUY_NO":
            token_id = signal.no_token_id
            token_side = "NO"
        else:
            token_id = signal.yes_token_id
            token_side = "YES"
        
        if not token_id:
            logger.error(f"Missing token ID for {signal.bracket_title}")
            return
        
        # Get current price
        _, best_ask = await self.pm_client.get_best_bid_ask(token_id)
        if best_ask is None:
            logger.error(f"No ask orders for {signal.bracket_title}")
            return
        
        # Slippage check
        # signal.market_price already contains the correct price for the direction:
        # - BUY_YES: YES ask price
        # - BUY_NO: NO ask price (NOT 1 - YES!)
        expected_price = signal.market_price
        slippage = abs(best_ask - expected_price) / expected_price
        if slippage > 0.10:  # 10% max slippage (markets are thin)
            logger.warning(
                f"Slippage too high for {signal.bracket_title}: "
                f"expected ${expected_price:.4f}, got ${best_ask:.4f} ({slippage:.1%})"
            )
            return
        
        # Calculate shares
        shares = self.pm_client.usd_to_shares(usd_size, best_ask)
        
        # First trade confirmation (interactive)
        if not self.dry_run and not self.first_trade_confirmed:
            confirmed = await self._confirm_first_trade(
                signal=signal,
                token_side=token_side,
                shares=shares,
                price=best_ask,
                usd_size=usd_size,
            )
            if not confirmed:
                logger.warning("First trade aborted by user")
                return
            self.first_trade_confirmed = True
        
        # Dry run - just log
        if self.dry_run:
            logger.info(
                f"[DRY RUN] Would {signal.direction}: {shares:.2f} {token_side} shares "
                f"@ ${best_ask:.4f} (${usd_size:.2f}) - {signal.bracket_title}"
            )
            # Still simulate for testing
            await self._simulate_trade(signal, usd_size)
            return
        
        # LIVE TRADE
        logger.info(
            f"🔴 LIVE ORDER: {signal.direction} {shares:.2f} {token_side} shares "
            f"@ ${best_ask:.4f} (${usd_size:.2f}) - {signal.bracket_title}"
        )
        
        result = await self.order_manager.submit_buy_order(
            token_id=token_id,
            market_id=signal.market_id,
            usd_amount=usd_size,
        )
        
        if result.success:
            # Record to database
            trade_id = str(uuid.uuid4())
            
            await self.db.insert_trade_live(
                trade_id=trade_id,
                market_id=signal.market_id,
                bracket_id=signal.bracket_id,
                bracket_title=signal.bracket_title,
                direction=signal.direction,
                entry_price=result.filled_price,
                quantity=usd_size,
                shares=result.filled_shares,
                timestamp=datetime.utcnow(),
                clob_token_id=token_id,
                yes_token_id=signal.yes_token_id,
                no_token_id=signal.no_token_id,
                signal_data={
                    "forecast_prob": signal.forecast_prob,
                    "market_price": signal.market_price,
                    "raw_edge": signal.raw_edge,
                    "effective_edge": signal.effective_edge,
                    "source": signal.source,
                },
            )
            
            # Record order
            if result.order_id:
                await self.db.insert_order(
                    order_id=result.order_id,
                    trade_id=trade_id,
                    token_id=token_id,
                    side="BUY",
                    size_shares=shares,
                    price=best_ask,
                    status="filled",
                )
                await self.db.update_order_filled(
                    result.order_id,
                    result.filled_shares,
                    result.filled_price,
                )
            
            # Update state
            self.bankroll -= usd_size
            
            # Create position for tracking
            trade = Trade(
                trade_id=trade_id,
                market_id=signal.market_id,
                bracket_id=signal.bracket_id,
                bracket_title=signal.bracket_title,
                direction=signal.direction,
                entry_price=result.filled_price,
                quantity=usd_size,
                timestamp=datetime.utcnow(),
                signal=signal,
                status="open",
            )
            position = Position(
                position_id=trade_id,
                trade=trade,
                current_price=result.filled_price,
                unrealized_pnl=0.0,
            )
            self.open_positions.append(position)
            
            # CRITICAL FIX 2026-02-18: Add to position_manager cache immediately
            # Prevents duplicate trades within same scan batch
            from .position_manager import LivePosition
            # Get the correct token_id based on direction
            actual_token_id = signal.no_token_id if signal.direction == "BUY_NO" else signal.yes_token_id
            if actual_token_id:
                new_live_pos = LivePosition(
                    token_id=actual_token_id,
                    shares=result.filled_shares,
                    bracket_title=signal.bracket_title,
                    bracket_id=signal.bracket_id,
                    market_id=signal.market_id,
                    direction=signal.direction,
                    entry_price=result.filled_price,
                    entry_cost=usd_size,
                    trade_id=trade_id,
                )
                self.position_manager._positions[actual_token_id] = new_live_pos
            
            logger.info(
                f"✅ TRADE FILLED: {signal.direction} {result.filled_shares:.2f} shares "
                f"@ ${result.filled_price:.4f} - {signal.bracket_title}"
            )
            
            # Send Discord alert
            webhook_url = self.config.get("monitoring.discord_webhook_live")
            if webhook_url:
                message = (
                    f"🔴 **LIVE TRADE**\n"
                    f"**{signal.direction}** {signal.bracket_title}\n"
                    f"• Shares: {result.filled_shares:.2f}\n"
                    f"• Price: ${result.filled_price:.4f}\n"
                    f"• Cost: ${usd_size:.2f}\n"
                    f"• Edge: {signal.effective_edge:.1%}"
                )
                await alerts.send_discord_alert(webhook_url, message)
        else:
            logger.error(f"Order failed for {signal.bracket_title}: {result.error}")
            
            # Send failure alert
            webhook_url = self.config.get("monitoring.discord_webhook_live")
            if webhook_url:
                message = (
                    f"❌ **ORDER FAILED**\n"
                    f"Market: {signal.bracket_title}\n"
                    f"Error: {result.error}"
                )
                await alerts.send_discord_alert(webhook_url, message)

    async def _confirm_first_trade(
        self,
        signal,
        token_side: str,
        shares: float,
        price: float,
        usd_size: float,
    ) -> bool:
        """Request confirmation for first live trade.
        
        - If running with TTY (IDE): Terminal prompt, type "YES" to confirm
        - If running headless: Discord @mention, wait for CLI confirm command
        
        Returns True if user confirms, False otherwise.
        """
        import json
        from pathlib import Path
        
        trade_details = {
            "direction": signal.direction,
            "market": signal.bracket_title,
            "token_side": token_side,
            "shares": round(shares, 2),
            "price": round(price, 4),
            "total_usd": round(usd_size, 2),
            "edge": f"{signal.effective_edge:.1%}",
        }
        
        # Check if we have a TTY (running in IDE/terminal)
        has_tty = sys.stdin.isatty() if hasattr(sys.stdin, 'isatty') else False
        
        if has_tty:
            # Terminal confirmation
            print("\n" + "="*60)
            print("⚠️  FIRST LIVE TRADE - CONFIRMATION REQUIRED")
            print("="*60)
            print(f"About to place REAL order on Polymarket:")
            print(f"  Action:  {trade_details['direction']}")
            print(f"  Market:  {trade_details['market']}")
            print(f"  Token:   {trade_details['token_side']}")
            print(f"  Shares:  {trade_details['shares']}")
            print(f"  Price:   ${trade_details['price']}")
            print(f"  Total:   ${trade_details['total_usd']}")
            print(f"  Edge:    {trade_details['edge']}")
            print("="*60)
            print()
            
            try:
                confirm = input("Type YES to confirm, anything else to abort: ")
                return confirm.strip().upper() == "YES"
            except EOFError:
                logger.warning("No TTY input available")
                return False
        
        # Headless mode: Discord confirmation
        logger.info("Running headless - requesting Discord confirmation")
        
        # Write pending confirmation to file
        confirm_file = Path("data/pending_trade_confirm.json")
        confirm_file.parent.mkdir(parents=True, exist_ok=True)
        
        pending_data = {
            "trade": trade_details,
            "status": "pending",
            "requested_at": datetime.utcnow().isoformat(),
        }
        confirm_file.write_text(json.dumps(pending_data, indent=2))
        
        # Send Discord alert
        webhook_url = self.config.get("monitoring.discord_webhook_live")
        if webhook_url:
            message = (
                f"<@421696873821372416>\n"  # @Drip
                f"⚠️ **FIRST TRADE CONFIRMATION REQUIRED**\n\n"
                f"Bot is running headless. About to place REAL order:\n"
                f"```\n"
                f"Action:  {trade_details['direction']}\n"
                f"Market:  {trade_details['market']}\n"
                f"Token:   {trade_details['token_side']}\n"
                f"Shares:  {trade_details['shares']}\n"
                f"Price:   ${trade_details['price']}\n"
                f"Total:   ${trade_details['total_usd']}\n"
                f"Edge:    {trade_details['edge']}\n"
                f"```\n\n"
                f"Reply here to confirm or abort, and I'll run the command.\n"
                f"_Waiting up to 5 minutes..._"
            )
            await alerts.send_discord_alert(webhook_url, message)
        else:
            logger.error("No Discord webhook configured - cannot request confirmation!")
            return False
        
        # Poll for confirmation (5 min timeout)
        timeout = 300  # 5 minutes
        poll_interval = 5  # Check every 5 seconds
        elapsed = 0
        
        while elapsed < timeout:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            
            if confirm_file.exists():
                try:
                    data = json.loads(confirm_file.read_text())
                    if data.get("status") == "confirmed":
                        confirm_file.unlink()  # Clean up
                        logger.info("Trade confirmed via CLI")
                        
                        # Send confirmation to Discord
                        await alerts.send_discord_alert(webhook_url, "✅ **Trade confirmed!** Executing...")
                        return True
                    elif data.get("status") == "aborted":
                        confirm_file.unlink()  # Clean up
                        logger.warning("Trade aborted via CLI")
                        
                        await alerts.send_discord_alert(webhook_url, "❌ **Trade aborted.**")
                        return False
                except:
                    pass
        
        # Timeout
        logger.warning("Trade confirmation timed out")
        if confirm_file.exists():
            confirm_file.unlink()
        
        await alerts.send_discord_alert(webhook_url, "⏰ **Confirmation timed out.** Trade aborted.")
        return False

    async def _close_position_live(
        self,
        position: Position,
        reason: str = "stop_loss",
    ):
        """Close a live position by selling tokens.
        
        CRITICAL: Uses _closing_in_progress guard to prevent race condition
        where both forecast and Wunderground stop-loss try to close simultaneously.
        
        Args:
            position: Position to close
            reason: Why closing (stop_loss, manual)
        """
        trade = position.trade
        
        # CRITICAL: Race condition guard
        # Prevents duplicate sell orders if both stop-loss systems trigger at once
        if trade.trade_id in self._closing_in_progress:
            logger.debug(f"Position {trade.trade_id} already being closed, skipping")
            return
        
        self._closing_in_progress.add(trade.trade_id)
        
        try:
            await self._close_position_live_impl(position, reason)
        finally:
            # Always remove from closing set, even if close fails
            self._closing_in_progress.discard(trade.trade_id)

    async def _close_position_live_impl(
        self,
        position: Position,
        reason: str,
    ):
        """Internal implementation of position close (after race guard)."""
        trade = position.trade
        
        # Get token ID and shares
        # Need to look up from DB since paper Position doesn't have token info
        db_trade = None
        trades = await self.db.get_open_trades_with_tokens()
        for t in trades:
            if t["trade_id"] == trade.trade_id:
                db_trade = t
                break
        
        if not db_trade or not db_trade.get("clob_token_id"):
            logger.error(f"Cannot close position - no token ID found for {trade.bracket_title}")
            return
        
        token_id = db_trade["clob_token_id"]
        shares = db_trade.get("shares", 0)
        
        if shares <= 0:
            logger.error(f"Cannot close position - no shares recorded for {trade.bracket_title}")
            return
        
        if self.dry_run:
            logger.info(f"[DRY RUN] Would sell {shares:.2f} shares of {trade.bracket_title}")
            await self._close_position(position, position.current_price, reason)
            return
        
        # Determine if this is a stop-loss exit (uses aggressive retry)
        is_stop_loss = "stop_loss" in reason.lower()
        
        logger.info(f"🔴 CLOSING POSITION ({reason}): Selling {shares:.2f} shares - {trade.bracket_title}")
        
        result = await self.order_manager.submit_sell_order(
            token_id=token_id,
            market_id=trade.market_id,
            shares=shares,
            position_cost=trade.quantity,
            is_stop_loss=is_stop_loss,
        )
        
        if result.success:
            # Calculate P&L
            exit_value = result.filled_shares * result.filled_price
            entry_cost = trade.quantity
            realized_pnl = exit_value - entry_cost
            
            # Update DB
            await self.db.update_trade_exit(
                trade.trade_id,
                result.filled_price,
                datetime.utcnow(),
                realized_pnl,
            )
            
            # Update state
            self.bankroll += exit_value
            self.open_positions.remove(position)
            
            closed = ClosedPosition(
                position=position,
                exit_price=result.filled_price,
                exit_time=datetime.utcnow(),
                realized_pnl=realized_pnl,
            )
            self.closed_positions.append(closed)
            
            logger.info(
                f"✅ POSITION CLOSED: {trade.bracket_title} - "
                f"P&L: ${realized_pnl:+.2f}"
            )
            
            # Discord alert
            webhook_url = self.config.get("monitoring.discord_webhook_live")
            if webhook_url:
                emoji = "🟢" if realized_pnl >= 0 else "🔴"
                message = (
                    f"{emoji} **POSITION CLOSED** ({reason})\n"
                    f"Market: {trade.bracket_title}\n"
                    f"• Exit Price: ${result.filled_price:.4f}\n"
                    f"• P&L: ${realized_pnl:+.2f}"
                )
                await alerts.send_discord_alert(webhook_url, message)
            
            # Add to cooldown if this was a stop-loss exit
            if is_stop_loss:
                import time
                self._sl_cooldown[token_id] = time.time()
                self._persist_sl_cooldown()  # 2026-02-17: Persist for crash recovery
                logger.info(f"Added {trade.bracket_title} to SL cooldown ({self._sl_cooldown_hours}h)")
        else:
            logger.error(f"Failed to close position {trade.bracket_title}: {result.error}")
            
            # CRITICAL: Verify on-chain if position actually still exists
            # The sell may have succeeded even if we got an error response
            # 2026-02-17: Handle None return from get_token_balance
            try:
                actual_balance = await self.pm_client.get_token_balance(token_id)

                if actual_balance is None:
                    logger.warning(f"Could not verify chain balance for {trade.bracket_title} - API error")
                elif actual_balance < 0.01:  # Position is actually gone!
                    logger.warning(
                        f"⚠️ Sell failed but ON-CHAIN shows 0 balance - position was closed! "
                        f"Cleaning up DB for {trade.bracket_title}"
                    )
                    
                    # Mark as closed in DB (unknown P&L since we don't know exact exit price)
                    await self.db.update_trade_exit(
                        trade.trade_id,
                        0.0,  # Unknown exit price
                        datetime.utcnow(),
                        -trade.quantity,  # Assume worst case (lost entire position)
                    )
                    
                    # Remove from memory
                    if position in self.open_positions:
                        self.open_positions.remove(position)
                    
                    # Discord notification
                    webhook_url = self.config.get("monitoring.discord_webhook_live")
                    if webhook_url:
                        message = (
                            f"🔄 **Position cleanup**: {trade.bracket_title}\n"
                            f"Sell order errored but chain shows 0 balance.\n"
                            f"Position removed from tracking."
                        )
                        await alerts.send_discord_alert(webhook_url, message)
                    return  # Don't alert for manual intervention
                else:
                    logger.info(f"On-chain balance still shows {actual_balance:.2f} shares - position still open")
            except Exception as e:
                logger.error(f"Failed to verify on-chain balance: {e}")
            
            # CRITICAL: Alert on failed stop-loss - needs manual intervention
            webhook_url = self.config.get("monitoring.discord_webhook_live")
            if webhook_url and is_stop_loss:
                message = (
                    f"<@421696873821372416>\n"  # @Drip
                    f"🚨 **STOP-LOSS FAILED - MANUAL INTERVENTION REQUIRED**\n\n"
                    f"Market: {trade.bracket_title}\n"
                    f"Shares: {shares:.2f}\n"
                    f"Reason: {reason}\n"
                    f"Error: {result.error}\n\n"
                    f"⚠️ Position may be stuck! Check Polymarket manually."
                )
                await alerts.send_discord_alert(webhook_url, message)

    async def _close_position_by_token(
        self,
        token_id: str,
        shares: float,
        bracket_title: str,
        reason: str = "stop_loss",
    ):
        """Close a position by token ID (API-first method).
        
        Used by forecast SL when we have token info from position_manager.
        
        Args:
            token_id: The CLOB token ID
            shares: Number of shares to sell
            bracket_title: Market title for logging
            reason: Why closing
        """
        # Race condition guard
        if token_id in self._closing_in_progress:
            logger.debug(f"Position {token_id[:20]} already being closed, skipping")
            return
        
        self._closing_in_progress.add(token_id)
        
        try:
            if shares <= 0.01:
                logger.warning(f"No shares to close for {bracket_title}")
                return
            
            if self.dry_run:
                logger.info(f"[DRY RUN] Would sell {shares:.2f} shares of {bracket_title}")
                return
            
            is_stop_loss = "stop_loss" in reason.lower()
            
            logger.info(f"🔴 CLOSING POSITION ({reason}): Selling {shares:.2f} shares - {bracket_title}")
            
            # Submit sell order
            result = await self.order_manager.submit_sell_order(
                token_id=token_id,
                market_id="",  # Not needed for sell
                shares=shares,
                position_cost=0,  # Unknown, will calculate P&L from fill
                is_stop_loss=is_stop_loss,
            )
            
            if result.success:
                exit_value = result.filled_shares * result.filled_price
                
                logger.info(
                    f"✅ POSITION CLOSED: {bracket_title} - "
                    f"Sold {result.filled_shares:.2f} @ ${result.filled_price:.4f}"
                )
                
                # Refresh positions from chain
                await self.position_manager.refresh_positions()
                
                # Discord alert
                webhook_url = self.config.get("monitoring.discord_webhook_live")
                if webhook_url:
                    message = (
                        f"🔴 **POSITION CLOSED** ({reason})\n"
                        f"Market: {bracket_title}\n"
                        f"• Exit Price: ${result.filled_price:.4f}\n"
                        f"• Shares: {result.filled_shares:.2f}"
                    )
                    await alerts.send_discord_alert(webhook_url, message)
                
                # Add to cooldown
                if is_stop_loss:
                    import time
                    self._sl_cooldown[token_id] = time.time()
                    self._persist_sl_cooldown()  # 2026-02-17: Persist for crash recovery
                    logger.info(f"Added {bracket_title} to SL cooldown ({self._sl_cooldown_hours}h)")
            else:
                logger.error(f"Failed to close position {bracket_title}: {result.error}")
                
                webhook_url = self.config.get("monitoring.discord_webhook_live")
                if webhook_url and is_stop_loss:
                    message = (
                        f"<@421696873821372416>\n"
                        f"🚨 **STOP-LOSS FAILED**\n\n"
                        f"Market: {bracket_title}\n"
                        f"Shares: {shares:.2f}\n"
                        f"Error: {result.error}"
                    )
                    await alerts.send_discord_alert(webhook_url, message)
        finally:
            self._closing_in_progress.discard(token_id)

    async def _send_pnl_report(self, is_daily: bool = False):
        """Send PnL report to Discord - LIVE version using Data API.
        
        2026-02-18: Rewritten to use Data API (same as startup status).
        
        Args:
            is_daily: Whether this is the daily summary
        """
        webhook_url = self.config.get("monitoring.discord_webhook_live")
        if not webhook_url:
            logger.warning("No live Discord webhook configured for PnL report")
            return

        try:
            # Refresh positions from Data API
            positions = await self.position_manager.refresh_positions()
            
            # Get cash balance
            try:
                cash = await self.pm_client.get_usdc_balance()
            except Exception as e:
                logger.warning(f"Failed to get USDC balance: {e}")
                cash = 0.0
            
            # Calculate totals from Data API positions (only active, non-resolved)
            total_cost = 0.0
            total_value = 0.0
            
            # Filter out resolved positions (current_value = 0)
            active_positions = []
            for p in positions:
                if p.current_value is not None and p.current_value < 0.01:
                    continue
                if p.current_price is not None and p.current_price < 0.01:
                    continue
                    
                if p.entry_cost:
                    total_cost += p.entry_cost
                if p.current_value:
                    total_value += p.current_value
                elif p.shares and p.current_price:
                    total_value += p.shares * p.current_price
                
                active_positions.append(p)
            
            # Portfolio stats
            total_portfolio = cash + total_value
            unrealized_pnl = total_value - total_cost
            realized_pnl = await self.get_total_pnl()
            total_pnl = realized_pnl + unrealized_pnl
            
            # Win rate from closed positions
            closed_count = len(self.closed_positions)
            wins = sum(1 for p in self.closed_positions if p.realized_pnl > 0)
            win_rate = (wins / closed_count * 100) if closed_count > 0 else 0
            
            # Format message header
            report_type = "📅 DAILY REPORT" if is_daily else "📊 HOURLY UPDATE"
            message = f"**{report_type}** ({datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC)\n\n"
            
            # Position table
            message += "```\n"
            message += "📊 Open Positions\n"
            message += f"{'Market':<20}| {'Temp':<10}| {'Side':<4}| {'Entry':<7}| {'Current':<7}| {'Cost':<6}| {'Value':<7}| P&L\n"
            message += "-" * 90 + "\n"
            
            for p in active_positions:
                # Parse title: "Will the highest temperature in X be Y on February Z?"
                title = p.bracket_title or "Unknown"
                
                # Extract city and date
                city = "Unknown"
                temp = ""
                date_num = ""
                
                if " in " in title and " be " in title:
                    city_part = title.split(" in ")[1].split(" be ")[0].strip()
                    city = city_part[:15]
                    
                    temp_part = title.split(" be ")[1].split(" on ")[0].strip()
                    
                    # Parse temperature - convert "between X-Y°F" to "X-Y°F"
                    if "between " in temp_part:
                        temp = temp_part.replace("between ", "")[:10]
                    elif " or " in temp_part:
                        temp = temp_part.replace(" or higher", "+").replace(" or lower", "-")[:10]
                    else:
                        temp = temp_part[:10]
                    
                    if " on " in title:
                        date_part = title.split(" on ")[-1].rstrip("?").strip()
                        parts = date_part.split()
                        if len(parts) >= 2:
                            date_num = parts[-1]
                
                market_name = f"{city} {date_num}"
                side = "NO" if p.direction and "NO" in p.direction else "YES"
                
                entry = p.entry_price or 0
                current = p.current_price or entry
                cost = p.entry_cost or 0
                value = p.current_value or 0
                pnl = value - cost
                pnl_pct = (pnl / cost * 100) if cost > 0 else 0
                
                pnl_str = f"${pnl:+.2f} ({pnl_pct:+.0f}%)"
                
                message += f"{market_name:<20}| {temp:<10}| {side:<4}| ${entry:<6.2f}| ${current:<6.2f}| ${cost:<5.2f}| ${value:<6.2f}| {pnl_str}\n"
            
            message += "\n"
            message += f"Total: Cost ${total_cost:.2f} | Value ${total_value:.2f} | P&L ${unrealized_pnl:+.2f}\n"
            message += f"Cash: ${cash:.2f} | Portfolio: ${total_portfolio:.2f}\n"
            message += f"Positions: {len(active_positions)} | Exposure: ${total_cost:.2f} / ${self.max_exposure:.2f} | Win Rate: {win_rate:.0f}%\n"
            message += "```"

            await alerts.send_discord_alert(webhook_url, message)
            logger.info(f"Sent {report_type.lower()} to live Discord webhook")

        except Exception as e:
            logger.error(f"Error sending live PnL report: {e}")

