"""Paper trading engine with asyncio scheduling.

Bug Fix #3: Uses asyncio for scheduling, NO schedule library.
"""

import asyncio
import uuid
from datetime import datetime, time, timedelta
from typing import List

from loguru import logger

from ..core.config import Config
from ..core.database import Database
from ..core.models import ClosedPosition, Position, Trade
from ..data import polymarket_api, weather_api
from ..strategy import conservative_no, edge_calculator, position_sizer, shift_detector
from ..monitoring import alerts


class PaperTradingEngine:
    """Paper trading engine."""

    def __init__(self, config: Config, db: Database):
        """Initialize paper trading engine.

        Args:
            config: Configuration object
            db: Database instance
        """
        self.config = config
        self.db = db

        # State - use paper-specific config
        self.bankroll = config.get("paper.initial_bankroll", 1000.0)
        self.open_positions: List[Position] = []
        self.closed_positions: List[ClosedPosition] = []

        # Parameters
        self.slippage = config.get("paper_trading.slippage", 0.01)
        self.min_edge = config.get("trading.min_edge", 0.07)
        # NOTE: execution_cost removed - now using spread-based edge calculation
        self.convergence_filter = config.get("trading.convergence_filter", 0.92)
        
        # Risk limits - paper trading specific
        self.max_exposure = config.get("paper.max_exposure", 1000.0)
        self.max_position = config.get("paper.max_position", 100.0)
        self.stop_loss_price = config.get("trading.stop_loss_price", 0.55)

        # Position sizing
        self.kelly_multiplier = config.get("position_sizing.kelly_multiplier", 0.5)
        self.max_bankroll_pct = config.get("position_sizing.max_bankroll_pct", 0.10)
        self.max_city_date_exposure = config.get("position_sizing.max_city_date_exposure", 50.0)
        
        logger.info(f"Paper trading risk limits: max_exposure=${self.max_exposure}, max_position=${self.max_position}, stop_loss={self.stop_loss_price}")

        # Strategy
        self.strategy_params = config.get("strategy.params", {})

        logger.info(f"Paper trading engine initialized with ${self.bankroll:.2f} bankroll")

    async def _load_positions_from_db(self):
        """Load existing positions (open and closed) from database on startup."""
        try:
            # Clear existing positions to avoid duplicates
            self.open_positions = []
            self.closed_positions = []
            initial_bankroll = self.config.get("paper_trading.initial_bankroll", 1000.0)
            self.bankroll = initial_bankroll
            
            # Load open positions
            open_trades = await self.db.get_open_trades()
            for trade_data in open_trades:
                # Parse timestamp string to datetime
                timestamp = trade_data['timestamp']
                if isinstance(timestamp, str):
                    timestamp = datetime.fromisoformat(timestamp)
                
                trade = Trade(
                    trade_id=trade_data['trade_id'],
                    market_id=trade_data['market_id'],
                    bracket_id=trade_data['bracket_id'],
                    bracket_title=trade_data['bracket_title'],
                    direction=trade_data['direction'],
                    entry_price=trade_data['entry_price'],
                    quantity=trade_data['quantity'],
                    timestamp=timestamp,
                    signal=None,  # Signal not needed for tracking
                    status='open'
                )
                position = Position(
                    position_id=trade.trade_id,
                    trade=trade,
                    current_price=trade.entry_price,
                    unrealized_pnl=0.0
                )
                self.open_positions.append(position)
                self.bankroll -= trade.quantity
            
            if self.open_positions:
                logger.info(f"Loaded {len(self.open_positions)} existing open positions")
                for pos in self.open_positions:
                    logger.info(f"  - {pos.trade.bracket_title}: ${pos.trade.quantity:.2f}")
            
            # Load closed positions for PnL tracking
            closed_trades = await self.db.get_closed_trades()
            for trade_data in closed_trades:
                timestamp = trade_data['timestamp']
                if isinstance(timestamp, str):
                    timestamp = datetime.fromisoformat(timestamp)
                exit_time = trade_data.get('exit_time')
                if exit_time and isinstance(exit_time, str):
                    exit_time = datetime.fromisoformat(exit_time)
                
                trade = Trade(
                    trade_id=trade_data['trade_id'],
                    market_id=trade_data['market_id'],
                    bracket_id=trade_data['bracket_id'],
                    bracket_title=trade_data['bracket_title'],
                    direction=trade_data['direction'],
                    entry_price=trade_data['entry_price'],
                    quantity=trade_data['quantity'],
                    timestamp=timestamp,
                    signal=None,
                    status='closed'
                )
                position = Position(
                    position_id=trade.trade_id,
                    trade=trade,
                    current_price=trade_data.get('exit_price', trade.entry_price),
                    unrealized_pnl=0.0
                )
                closed = ClosedPosition(
                    position=position,
                    exit_price=trade_data.get('exit_price', 0),
                    exit_time=exit_time or datetime.utcnow(),
                    realized_pnl=trade_data.get('realized_pnl', 0)
                )
                self.closed_positions.append(closed)
            
            if self.closed_positions:
                total_pnl = sum(p.realized_pnl for p in self.closed_positions)
                # Add realized P&L to bankroll (positions already returned their cost when closed)
                self.bankroll += total_pnl
                logger.info(f"Loaded {len(self.closed_positions)} closed positions (Total PnL: ${total_pnl:.2f})")
                
        except Exception as e:
            logger.error(f"Error loading positions: {e}")

    async def run(self):
        """Main entry point - run paper trading engine.

        Bug Fix #3: Uses asyncio for scheduling, NOT schedule library.
        """
        logger.info("Starting paper trading engine")

        # Load existing positions from database
        await self._load_positions_from_db()

        # Run immediate scan on startup
        logger.info("Running initial market scan on startup...")
        try:
            await self._full_scan()
        except Exception as e:
            logger.error(f"Initial scan failed: {e}")

        # Start background tasks
        tasks = [
            asyncio.create_task(self._scheduled_scan_loop()),
            asyncio.create_task(self._resolution_check_loop()),
            asyncio.create_task(self._pnl_report_loop()),
            asyncio.create_task(shift_detector.monitor_forecast_shifts(
                self.config, self.db,
                self.config.get("weather.shift_threshold", 2.0)
            )),
        ]

        # Run forever
        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            logger.info("Shutting down paper trading engine")
        except Exception as e:
            logger.error(f"Error in paper trading engine: {e}")
            raise

    async def _scheduled_scan_loop(self):
        """Run full scans at scheduled times using asyncio.

        Supports either:
        - scan_interval_minutes: Fixed interval between scans (preferred)
        - scan_times_utc: Explicit list of HH:MM times (legacy)
        """
        # Check for interval-based scanning (preferred)
        scan_interval = self.config.get("schedule.scan_interval_minutes")
        
        if scan_interval:
            logger.info(f"Scheduled scan loop started (every {scan_interval} minutes)")
            
            while True:
                try:
                    await asyncio.sleep(scan_interval * 60)
                    logger.info("Running scheduled market scan")
                    await self._full_scan()
                except Exception as e:
                    logger.error(f"Error in scheduled scan loop: {e}")
                    await asyncio.sleep(60)  # Wait 1 minute before retry
        else:
            # Legacy time-based scanning
            scan_times = self.config.get("schedule.scan_times_utc", ["07:15", "13:15", "19:15", "01:15"])
            logger.info(f"Scheduled scan loop started (times: {scan_times})")

            while True:
                try:
                    now = datetime.utcnow()
                    next_scan = self._calculate_next_scan_time(now, scan_times)

                    sleep_seconds = (next_scan - now).total_seconds()
                    logger.info(f"Next scan at {next_scan.strftime('%Y-%m-%d %H:%M:%S')} UTC "
                               f"(in {sleep_seconds/60:.1f} minutes)")

                    await asyncio.sleep(sleep_seconds)

                    logger.info("Running scheduled market scan")
                    await self._full_scan()

                except Exception as e:
                    logger.error(f"Error in scheduled scan loop: {e}")
                    await asyncio.sleep(60)  # Wait 1 minute before retry

    def _calculate_next_scan_time(self, now: datetime, scan_times: List[str]) -> datetime:
        """Calculate next scan time.

        Args:
            now: Current time
            scan_times: List of scan times in "HH:MM" format

        Returns:
            Next scan datetime
        """
        scan_datetimes = []

        for time_str in scan_times:
            hour, minute = map(int, time_str.split(":"))
            scan_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

            # If time has passed today, schedule for tomorrow
            if scan_time <= now:
                scan_time += timedelta(days=1)

            scan_datetimes.append(scan_time)

        # Return earliest
        return min(scan_datetimes)

    async def _full_scan(self):
        """Run full market scan."""
        try:
            # Fetch all active markets
            markets = await polymarket_api.fetch_active_markets()

            if not markets:
                logger.warning("No active markets found")
                return

            logger.info(f"Scanning {len(markets)} markets")

            # Get weather config
            weights = self.config.get("weather.ensemble_weights", {"ecmwf": 0.5, "gfs": 0.3, "nws": 0.2})
            uncertainty_floor_multi = self.config.get("weather.uncertainty_floor_multi", 1.5)
            uncertainty_floor_single = self.config.get("weather.uncertainty_floor_single", 2.5)
            cities = self.config.get_all_cities()

            all_signals = []

            # For each market
            for market in markets:
                try:
                    # Get city config
                    city_config = cities.get(market.city.lower())
                    if not city_config:
                        logger.warning(f"No config for city: {market.city}")
                        continue

                    # Fetch forecast
                    forecast = await weather_api.get_forecast(
                        market.city,
                        city_config,
                        market.target_date,
                        weights,
                        uncertainty_floor_multi,
                        uncertainty_floor_single
                    )

                    # Save forecast
                    await self.db.insert_forecast(forecast)

                    # Save market snapshot
                    await self.db.insert_market_snapshot(market, datetime.utcnow())

                    # Calculate edge (city-specific thresholds)
                    signals = edge_calculator.calculate_market_edge(
                        forecast, market,
                        min_edge=self.min_edge,
                        convergence_threshold=self.convergence_filter,
                        city=market.city
                    )

                    if signals:
                        # Apply conservative NO strategy
                        distance_range = tuple(self.strategy_params.get("distance_from_forecast", [2, 4]))
                        no_price_range = tuple(self.strategy_params.get("no_price_range", [0.70, 0.90]))

                        opportunities = conservative_no.find_conservative_no_opportunities(
                            forecast, market, signals,
                            distance_range, no_price_range
                        )

                        all_signals.extend(opportunities)

                except Exception as e:
                    logger.error(f"Error processing market {market.market_id}: {e}")
                    continue

            # Execute trades - sort by edge (highest first) to prioritize best opportunities
            if all_signals:
                all_signals.sort(key=lambda s: s.effective_edge, reverse=True)
                logger.info(f"Found {len(all_signals)} trading opportunities (highest edge: {all_signals[0].effective_edge:.1%})")
                await self._execute_signals(all_signals)
            else:
                logger.info("No trading opportunities found")

        except Exception as e:
            logger.error(f"Error in full scan: {e}")

    async def _execute_signals(self, signals: List):
        """Execute paper trades for signals.

        Args:
            signals: List of Signal objects
        """
        # ALWAYS get current exposure from DB (source of truth)
        current_exposure = await self.db.get_current_exposure()
        
        # Check if max exposure reached BEFORE processing any signals
        if current_exposure >= self.max_exposure:
            logger.warning(f"⚠️ MAX EXPOSURE REACHED: ${current_exposure:.2f} >= ${self.max_exposure:.2f}")
            logger.warning("Sitting out of new trades. Monitoring positions for stop-loss and resolution only.")
            return
        
        available_exposure = self.max_exposure - current_exposure
        logger.info(f"Current exposure: ${current_exposure:.2f} / ${self.max_exposure:.2f} (${available_exposure:.2f} available)")
        
        # Get existing bracket IDs from DB to avoid duplicates
        existing_bracket_ids = await self.db.get_open_bracket_ids()

        # Build per-city exposure map from open trades (conservative: sums across dates)
        city_exposure = {}
        open_trades = await self.db.get_open_trades()
        all_known_cities = set(self.config.get("whitelists.two_day", [])) | set(self.config.get("whitelists.one_day", []))
        for trade in open_trades:
            title_lower = trade["bracket_title"].lower()
            trade_city = None
            for c in all_known_cities:
                if c.replace('_', ' ') in title_lower:
                    trade_city = c
                    break
            if trade_city:
                cost = trade.get("entry_cost_usd") or trade.get("quantity", 0)
                city_exposure[trade_city] = city_exposure.get(trade_city, 0) + float(cost or 0)

        # Load blacklist
        blacklisted_cities = set(self.config.get("blacklist.cities", []))

        for signal in signals:
            try:
                # CRITICAL: Skip blacklisted cities
                # Extract city from bracket_title
                signal_city = None
                title_lower = signal.bracket_title.lower()
                for city in blacklisted_cities:
                    city_name = city.replace('_', ' ')
                    if city_name in title_lower:
                        signal_city = city
                        break
                
                if signal_city:
                    logger.debug(f"Skipping {signal.bracket_title} - city '{signal_city}' is blacklisted")
                    continue
                
                # Skip if we already have a position in this bracket
                if signal.bracket_id in existing_bracket_ids:
                    logger.debug(f"Skipping {signal.bracket_title} - already have position")
                    continue
                
                # Re-check exposure limit before each trade
                if current_exposure >= self.max_exposure:
                    logger.warning(f"Max exposure reached during execution, stopping.")
                    break
                
                # Per-city exposure cap
                sig_city = signal.forecast.city.lower().replace(" ", "_").replace("-", "_")
                cd_exp = city_exposure.get(sig_city, 0)
                cd_remaining = max(0, self.max_city_date_exposure - cd_exp)
                if cd_remaining <= 0:
                    logger.info(f"Skipping {signal.bracket_title} - city cap reached (${cd_exp:.2f} >= ${self.max_city_date_exposure:.0f})")
                    continue

                # Size position
                size = position_sizer.size_position(
                    signal, self.bankroll, current_exposure,
                    self.kelly_multiplier, self.max_position,
                    self.max_exposure, self.max_bankroll_pct
                )
                # Clamp to remaining city budget
                if size > cd_remaining:
                    logger.info(f"Clamping {signal.bracket_title} from ${size:.2f} to ${cd_remaining:.2f} (city cap)")
                    size = cd_remaining

                if size > 0:
                    await self._simulate_trade(signal, size)
                    current_exposure += size
                    city_exposure[sig_city] = cd_exp + size
                    existing_bracket_ids.add(signal.bracket_id)  # Track new position

            except Exception as e:
                logger.error(f"Error executing signal: {e}")
                continue

    async def _simulate_trade(self, signal, size: float):
        """Simulate paper trade.

        Args:
            signal: Trading signal
            size: Position size in USD
        """
        # Entry price is the actual CLOB ask price for the token we're buying
        # signal.market_price should already be the correct price (yes_ask or no_ask)
        # Apply slippage to simulate market impact
        entry_price = signal.market_price + self.slippage
        
        # CRITICAL: Calculate shares from USD amount
        # shares = USD / price_per_share
        shares = size / entry_price
        
        # Token ID for the token we're actually holding
        token_id = signal.no_token_id if signal.direction == "BUY_NO" else signal.yes_token_id

        # Create trade with proper share tracking
        trade = Trade(
            trade_id=str(uuid.uuid4()),
            market_id=signal.market_id,
            bracket_id=signal.bracket_id,
            bracket_title=signal.bracket_title,
            direction=signal.direction,
            entry_price=entry_price,      # Actual price per share
            quantity=size,                 # USD amount (backward compat)
            timestamp=datetime.utcnow(),
            signal=signal,
            status="open",
            shares=shares,                 # Number of outcome tokens
            entry_cost_usd=size,           # Total USD spent
            token_id=token_id,             # Token we're holding
        )

        # Create position
        position = Position(
            position_id=trade.trade_id,
            trade=trade,
            current_price=entry_price,
            unrealized_pnl=0.0
        )

        # Update state
        self.bankroll -= size
        self.open_positions.append(position)

        # Save to database
        await self.db.insert_trade(trade)

        logger.info(f"PAPER TRADE: {signal.direction} {signal.bracket_title} "
                   f"${size:.2f} @ {entry_price:.3f} = {shares:.1f} shares (edge: {signal.effective_edge:.2%})")

        # Send alert
        webhook_url = self.config.get("monitoring.discord_webhook")
        if webhook_url:
            message = alerts.format_trade_alert(trade, signal)
            await alerts.send_discord_alert(webhook_url, message)

    async def _resolution_check_loop(self):
        """Check for market resolutions hourly.

        Bug Fix #3: Uses asyncio.sleep(), not schedule library.
        """
        check_interval = self.config.get("schedule.resolution_check_interval", 3600)  # 1 hour

        logger.info(f"Resolution check loop started (interval: {check_interval}s)")

        while True:
            try:
                await asyncio.sleep(check_interval)

                if not self.open_positions:
                    continue

                logger.info(f"Checking resolutions for {len(self.open_positions)} open positions")

                # Check each position
                for position in self.open_positions[:]:  # Copy list to allow removal
                    try:
                        # Get token IDs for this position's bracket
                        # Token IDs are stored on the signal, not the trade
                        yes_token = position.trade.signal.yes_token_id if position.trade.signal else None
                        no_token = position.trade.signal.no_token_id if position.trade.signal else None
                        
                        if not yes_token or not no_token:
                            # Fall back to old method if no token IDs
                            prices = await polymarket_api.get_market_prices(position.trade.market_id)
                            if position.trade.bracket_id in prices:
                                current_price = prices[position.trade.bracket_id]
                                position.update_price(current_price)
                                if current_price <= 0.01 or current_price >= 0.99:
                                    await self._close_position(position, current_price, reason="resolved")
                            continue
                        
                        # Fetch ACTUAL CLOB prices - YES and NO are INDEPENDENT
                        clob_prices = await polymarket_api.get_bracket_clob_prices(yes_token, no_token)
                        
                        yes_bid = clob_prices.get("yes_bid")
                        yes_ask = clob_prices.get("yes_ask")
                        no_bid = clob_prices.get("no_bid")
                        no_ask = clob_prices.get("no_ask")
                        
                        # Use ask price for display (what we'd pay to buy more)
                        # CRITICAL: YES and NO are INDEPENDENT order books - never derive one from the other!
                        if position.trade.direction == "BUY_NO":
                            display_price = no_ask  # None if not available (don't derive from YES!)
                            exit_price = no_bid  # What we'd get if we sell
                        else:  # BUY_YES
                            display_price = yes_ask  # None if not available
                            exit_price = yes_bid  # What we'd get if we sell
                        
                        if display_price:
                            position.update_price(display_price)
                        
                        # Check if market resolved (price at 0 or 1)
                        if display_price and (display_price <= 0.01 or display_price >= 0.99):
                            await self._close_position(position, display_price, reason="resolved")
                            continue
                        
                        # FORECAST-BASED EXIT: Exit if probability shifts against us
                        # Check if forecast now suggests our position is in danger
                        await self._check_forecast_exit(position)

                    except Exception as e:
                        logger.error(f"Error checking position {position.position_id}: {e}")
                        continue

            except Exception as e:
                logger.error(f"Error in resolution check loop: {e}")

    async def _check_forecast_exit(self, position: Position):
        """Check if forecast shift warrants exiting position.
        
        For BUY_NO positions: exit if probability of bracket being hit rises above threshold.
        This means our forecast confidence has eroded.
        
        NOTE: This is a best-effort check for paper trading. Live trading uses the
        more robust forecast_stop_loss module. If parsing fails, we skip the check.
        """
        from ..strategy.edge_calculator import calculate_bracket_probability
        from ..data.bracket_parser import parse_bracket
        
        # Exit threshold: if our calculated probability exceeds this, exit
        # For BUY_NO: we entered because P(bracket) was low (~5%)
        # Exit if P(bracket) rises above 30% (forecast shifted toward bracket)
        EXIT_PROBABILITY_THRESHOLD = 0.30
        
        try:
            trade = position.trade
            
            # Parse bracket title to get temperature bounds
            # Example: "Will the highest temperature in Dallas be between 68-69°F on February 14?"
            bracket_info = parse_bracket(trade.bracket_title)
            if not bracket_info:
                return  # Can't parse, skip forecast check
            
            # Extract city from market_id or bracket_title
            # Market ID format often includes city slug
            city = None
            title_lower = trade.bracket_title.lower()
            
            # Try to find city in bracket title
            city_keywords = [
                'dallas', 'new_york', 'new york', 'chicago', 'los_angeles', 'los angeles',
                'miami', 'seattle', 'atlanta', 'london', 'tokyo', 'seoul', 'toronto',
                'buenos_aires', 'buenos aires', 'ankara', 'wellington', 'paris', 'sydney'
            ]
            for kw in city_keywords:
                if kw.replace('_', ' ') in title_lower:
                    city = kw.replace(' ', '_')
                    break
            
            if not city:
                return  # Can't identify city
            
            # Get target date from bracket title
            import re
            from datetime import datetime
            date_match = re.search(r'(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d+)', title_lower)
            if not date_match:
                return
            
            month_name = date_match.group(1)
            day = int(date_match.group(2))
            month_map = {
                'january': 1, 'february': 2, 'march': 3, 'april': 4,
                'may': 5, 'june': 6, 'july': 7, 'august': 8,
                'september': 9, 'october': 10, 'november': 11, 'december': 12
            }
            month = month_map.get(month_name, 2)
            year = datetime.utcnow().year
            target_date = datetime(year, month, day)
            
            # Get current forecast
            from ..data import weather_api
            from ..core.config import get_config
            config = get_config()
            
            cities_config = config.get("cities", {})
            city_config = cities_config.get(city)
            if not city_config:
                return
            
            weights = config.get("weather.ensemble_weights", {"ecmwf": 0.6, "gfs": 0.4})
            
            forecast = await weather_api.get_forecast(
                city, city_config, target_date, weights,
                uncertainty_floor_multi=1.5,  # Will be overridden by calibration
                uncertainty_floor_single=2.5
            )
            
            # Calculate current probability of this bracket (with bias + calibrated sigma)
            current_prob = calculate_bracket_probability(forecast, bracket_info, city=city)
            
            # Check if we should exit
            if trade.direction == "BUY_NO" and current_prob > EXIT_PROBABILITY_THRESHOLD:
                logger.warning(
                    f"FORECAST EXIT: {trade.bracket_title} - "
                    f"P(bracket)={current_prob:.1%} > {EXIT_PROBABILITY_THRESHOLD:.0%} threshold. "
                    f"Forecast: {forecast.high_temp_c:.1f}°C ± {forecast.uncertainty_c:.1f}°C"
                )
                # Use current NO bid as exit price if available, else estimate
                exit_price = 1 - current_prob  # Rough estimate: NO value ≈ 1 - P(YES)
                await self._close_position(position, exit_price, reason="forecast_shift")
                
            elif trade.direction == "BUY_YES" and current_prob < (1 - EXIT_PROBABILITY_THRESHOLD):
                # For BUY_YES: exit if probability drops below threshold
                logger.warning(
                    f"FORECAST EXIT: {trade.bracket_title} - "
                    f"P(bracket)={current_prob:.1%} < {1 - EXIT_PROBABILITY_THRESHOLD:.0%} threshold. "
                    f"Forecast: {forecast.high_temp_c:.1f}°C ± {forecast.uncertainty_c:.1f}°C"
                )
                exit_price = current_prob
                await self._close_position(position, exit_price, reason="forecast_shift")
                
        except Exception as e:
            logger.debug(f"Forecast exit check failed for {position.trade.bracket_title}: {e}")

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

    async def _close_position(self, position: Position, exit_price: float, reason: str = "resolved"):
        """Close a position.

        Args:
            position: Position to close
            exit_price: The exit value per share (1.0 if resolved in our favor, 0.0 if against, or current price for stop-loss)
            reason: Why position was closed (resolved, stop_loss)
        """
        trade = position.trade
        entry_price = trade.entry_price
        
        # Get shares - use stored value or calculate from USD/price
        shares = trade.shares if trade.shares else (trade.quantity / entry_price)
        entry_cost_usd = trade.entry_cost_usd if trade.entry_cost_usd else trade.quantity
        
        # Calculate P&L based on shares
        # PnL = shares * (exit_value - entry_price)
        #
        # For resolved markets:
        #   - Won: exit_price = 1.0, PnL = shares * (1.0 - entry_price)
        #   - Lost: exit_price = 0.0, PnL = shares * (0.0 - entry_price) = -entry_cost_usd
        #
        # For early exit (stop-loss):
        #   - exit_price = current token bid price (what someone will pay for our tokens)
        #   - Apply slippage for realistic simulation
        
        # Initialize exit_price_adjusted before conditionals to avoid NameError
        exit_price_adjusted = exit_price
        
        if reason == "resolved":
            # No slippage on resolution - price is exactly 0 or 1
            if exit_price >= 0.99:
                # Resolved YES=1 (for BUY_YES this is a win, for BUY_NO this is a loss)
                if trade.direction == "BUY_YES":
                    realized_pnl = shares * (1.0 - entry_price)
                else:  # BUY_NO lost
                    realized_pnl = -entry_cost_usd  # Lost full investment
            else:  # exit_price <= 0.01
                # Resolved YES=0 (for BUY_NO this is a win, for BUY_YES this is a loss)
                if trade.direction == "BUY_NO":
                    realized_pnl = shares * (1.0 - entry_price)  # NO resolved to 1.0
                else:  # BUY_YES lost
                    realized_pnl = -entry_cost_usd  # Lost full investment
        else:
            # Early exit (stop-loss) - apply slippage
            exit_price_adjusted = exit_price - self.slippage
            realized_pnl = shares * (exit_price_adjusted - entry_price)
        
        # Calculate exit value for database (what we got back)
        exit_value = entry_cost_usd + realized_pnl
        
        # Determine exit price for database
        if reason == "resolved":
            # For resolved trades, store 1.0 (win) or 0.0 (loss)
            if (trade.direction == "BUY_YES" and exit_price >= 0.99) or \
               (trade.direction == "BUY_NO" and exit_price <= 0.01):
                exit_price_for_db = 1.0  # Won
            else:
                exit_price_for_db = 0.0  # Lost
        else:
            # For early exits, store the actual exit price (with slippage)
            exit_price_for_db = exit_price - self.slippage

        # Update state - add back the exit value (entry_cost + pnl)
        self.bankroll += exit_value
        self.open_positions.remove(position)

        closed = ClosedPosition(
            position=position,
            exit_price=exit_price_for_db,
            exit_time=datetime.utcnow(),
            realized_pnl=realized_pnl
        )
        self.closed_positions.append(closed)

        # Update database
        await self.db.update_trade_exit(
            position.trade.trade_id,
            exit_price_for_db,
            datetime.utcnow(),
            realized_pnl
        )

        # Record forecast accuracy on resolution
        if reason == "resolved":
            try:
                await self._record_forecast_accuracy(position.trade.bracket_title)
            except Exception as e:
                logger.debug(f"Forecast accuracy recording failed: {e}")

        reason_str = "RESOLVED" if reason == "resolved" else "STOP-LOSS"
        emoji = "✓" if realized_pnl >= 0 else "✗"
        logger.info(f"POSITION CLOSED [{reason_str}]: {position.trade.bracket_title} "
                   f"P&L: ${realized_pnl:.2f} (exit: {exit_price_adjusted:.3f})")

        # Send alert
        webhook_url = self.config.get("monitoring.discord_webhook")
        if webhook_url:
            trade_dict = {
                'bracket_title': position.trade.bracket_title,
                'direction': position.trade.direction,
                'entry_price': position.trade.entry_price,
                'quantity': position.trade.quantity
            }
            message = alerts.format_resolution_alert(trade_dict, exit_price_adjusted, realized_pnl)
            await alerts.send_discord_alert(webhook_url, message)

    async def get_current_exposure(self) -> float:
        """Get current total exposure from DB (source of truth)."""
        return await self.db.get_current_exposure()

    async def get_total_pnl(self) -> float:
        """Get total realized P&L from DB (source of truth)."""
        return await self.db.get_total_realized_pnl()

    async def _pnl_report_loop(self):
        """Send PnL reports every hour and daily at 23:59 UTC."""
        report_interval = 1 * 60 * 60  # 1 hour in seconds

        logger.info("PnL report loop started (every 1h + daily 23:59 UTC)")

        while True:
            try:
                now = datetime.utcnow()
                
                # Calculate time until next hour mark or 23:59
                next_hour = now.replace(minute=0, second=0, microsecond=0)
                while next_hour <= now:
                    next_hour += timedelta(hours=1)
                
                # Daily report at 23:59 UTC
                next_daily = now.replace(hour=23, minute=59, second=0, microsecond=0)
                if next_daily <= now:
                    next_daily += timedelta(days=1)
                
                # Wait for whichever is sooner
                next_report = min(next_hour, next_daily)
                sleep_seconds = (next_report - now).total_seconds()
                
                is_daily = next_report == next_daily
                report_type = "daily" if is_daily else "hourly"
                
                logger.info(f"Next {report_type} PnL report at {next_report.strftime('%H:%M')} UTC "
                           f"(in {sleep_seconds/60:.0f} min)")
                
                await asyncio.sleep(sleep_seconds)
                
                # Send report
                await self._send_pnl_report(is_daily=is_daily)

            except Exception as e:
                logger.error(f"Error in PnL report loop: {e}")
                await asyncio.sleep(300)  # Wait 5 min before retry

    async def _send_pnl_report(self, is_daily: bool = False):
        """Send PnL report to Discord.
        
        Args:
            is_daily: Whether this is the daily end-of-day report
        """
        webhook_url = self.config.get("monitoring.discord_webhook")
        if not webhook_url:
            return

        try:
            # Reload positions from database to ensure we're in sync
            await self._load_positions_from_db()
            
            # Get current prices for open positions
            markets = await polymarket_api.fetch_active_markets()
            prices = {}
            for m in markets:
                for b in m.brackets:
                    if b.bracket_id and b.current_price:
                        prices[b.bracket_id] = b.current_price

            # Build position list with current prices
            # Fetch ACTUAL CLOB prices for accurate P&L (YES and NO are INDEPENDENT)
            positions = []
            total_cost = 0
            total_value = 0
            
            for pos in self.open_positions:
                # Get token IDs for this bracket (stored on signal, not trade)
                yes_token = pos.trade.signal.yes_token_id if pos.trade.signal else None
                no_token = pos.trade.signal.no_token_id if pos.trade.signal else None
                
                # Default to entry price if we can't get current
                current = pos.trade.entry_price
                
                if yes_token and no_token:
                    # Fetch actual CLOB prices
                    clob_prices = await polymarket_api.get_bracket_clob_prices(yes_token, no_token)
                    
                    if pos.trade.direction == "BUY_NO":
                        # For NO position: use NO bid (what we can sell for) for value calculation
                        no_bid = clob_prices.get("no_bid")
                        if no_bid:
                            current = no_bid
                        else:
                            # No orderbook - check if market is resolved
                            resolution_price = await polymarket_api.get_resolution_price(
                                pos.trade.market_id, pos.trade.direction
                            )
                            current = resolution_price if resolution_price is not None else pos.trade.entry_price
                    else:  # BUY_YES
                        # For YES position: use YES bid (what we can sell for)
                        yes_bid = clob_prices.get("yes_bid")
                        if yes_bid:
                            current = yes_bid
                        else:
                            # No orderbook - check if market is resolved
                            resolution_price = await polymarket_api.get_resolution_price(
                                pos.trade.market_id, pos.trade.direction
                            )
                            current = resolution_price if resolution_price is not None else pos.trade.entry_price
                else:
                    # No token IDs stored - look them up from markets data
                    found_tokens = False
                    for m in markets:
                        for b in m.brackets:
                            if b.bracket_id == pos.trade.bracket_id:
                                if b.yes_token_id and b.no_token_id:
                                    clob_prices = await polymarket_api.get_bracket_clob_prices(
                                        b.yes_token_id, b.no_token_id
                                    )
                                    if pos.trade.direction == "BUY_NO":
                                        no_bid = clob_prices.get("no_bid")
                                        if no_bid:
                                            current = no_bid
                                        else:
                                            # Check resolution
                                            resolution_price = await polymarket_api.get_resolution_price(
                                                pos.trade.market_id, pos.trade.direction
                                            )
                                            current = resolution_price if resolution_price is not None else pos.trade.entry_price
                                    else:
                                        yes_bid = clob_prices.get("yes_bid")
                                        if yes_bid:
                                            current = yes_bid
                                        else:
                                            # Check resolution
                                            resolution_price = await polymarket_api.get_resolution_price(
                                                pos.trade.market_id, pos.trade.direction
                                            )
                                            current = resolution_price if resolution_price is not None else pos.trade.entry_price
                                    found_tokens = True
                                break
                        if found_tokens:
                            break
                    
                    if not found_tokens:
                        # Try checking resolution directly with market_id
                        resolution_price = await polymarket_api.get_resolution_price(
                            pos.trade.market_id, pos.trade.direction
                        )
                        if resolution_price is not None:
                            current = resolution_price
                        else:
                            current = pos.trade.entry_price
                            logger.warning(f"Could not find token IDs for {pos.trade.bracket_title}, using entry price")
                
                pos_dict = {
                    'bracket_title': pos.trade.bracket_title,
                    'direction': pos.trade.direction,
                    'entry_price': pos.trade.entry_price,
                    'quantity': pos.trade.quantity,
                    'current_price': current
                }
                positions.append(pos_dict)
                
                # Calculate value for this position
                cost = pos.trade.entry_cost_usd if pos.trade.entry_cost_usd else pos.trade.quantity
                shares = pos.trade.shares if pos.trade.shares else (cost / pos.trade.entry_price)
                
                # current is already the correct token price (NO for BUY_NO, YES for BUY_YES)
                value = shares * current
                total_cost += cost
                total_value += value

            # Calculate portfolio stats
            initial_bankroll = self.config.get("paper_trading.initial_bankroll", 1000.0)
            realized_pnl = await self.get_total_pnl()
            unrealized_pnl = total_value - total_cost
            total_pnl = realized_pnl + unrealized_pnl
            
            # Cash = bankroll (already accounts for open positions and realized P&L)
            cash = self.bankroll
            total_portfolio = cash + total_value
            
            # Win rate
            closed_count = len(self.closed_positions)
            wins = sum(1 for p in self.closed_positions if p.realized_pnl > 0)
            win_rate = (wins / closed_count * 100) if closed_count > 0 else 0

            # Format message
            report_type = "📅 DAILY REPORT" if is_daily else "📊 2-HOUR UPDATE"
            message = f"**{report_type}** ({datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC)\n\n"
            
            # Portfolio summary
            message += "**📈 PORTFOLIO SUMMARY**\n"
            message += "```\n"
            message += f"Portfolio:  ${total_portfolio:,.2f}  |  Cash: ${cash:,.2f}\n"
            message += f"Holdings:   ${total_value:,.2f} (cost: ${total_cost:,.2f})\n"
            message += f"────────────────────────────────────\n"
            message += f"Realized:   ${realized_pnl:+,.2f}  |  Unrealized: ${unrealized_pnl:+,.2f}\n"
            message += f"Total P&L:  ${total_pnl:+,.2f} ({total_pnl/initial_bankroll*100:+.1f}%)\n"
            message += f"────────────────────────────────────\n"
            message += f"Open: {len(self.open_positions)} | Closed: {closed_count} | Win: {win_rate:.0f}% ({wins}/{closed_count})\n"
            message += f"Exposure:   ${total_cost:,.2f} / ${self.max_exposure:,.2f} ({total_cost/self.max_exposure*100:.0f}%)\n"
            message += "```\n"
            
            # Position details - only show if not too many
            if len(positions) <= 15:
                message += alerts.format_position_update(positions)
            else:
                # Summary only for large portfolios
                message += f"*{len(positions)} positions - use `status` command for details*"

            await alerts.send_discord_alert(webhook_url, message)
            logger.info(f"Sent {report_type.lower()} to Discord")

        except Exception as e:
            logger.error(f"Error sending PnL report: {e}")
