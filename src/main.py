"""CLI entry point for weather trading bot."""

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import click
from loguru import logger

from .core.config import get_config
from .core.database import Database
from .data import polymarket_api, weather_api
from .execution.paper_trade import PaperTradingEngine
from .monitoring import daily_summary
from .strategy import conservative_no, edge_calculator


# Configure logger
logger.remove()
logger.add(sys.stderr, level="INFO", format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>")
logger.add("logs/bot_{time}.log", rotation="1 day", retention="30 days", level="DEBUG")


# Lock file management
LOCK_DIR = Path("data")
PAPER_LOCK = LOCK_DIR / "paper.lock"
LIVE_LOCK = LOCK_DIR / "live.lock"


def check_instance_running(lock_file: Path, mode: str) -> bool:
    """Check if another instance is already running.
    
    Args:
        lock_file: Path to lock file
        mode: 'paper' or 'live'
    
    Returns:
        True if another instance is running, False otherwise
    """
    if not lock_file.exists():
        return False
    
    try:
        with open(lock_file, 'r') as f:
            pid = int(f.read().strip())
        
        # Check if process is still running (Windows-compatible)
        import subprocess
        result = subprocess.run(
            ['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'],
            capture_output=True, text=True
        )
        if str(pid) in result.stdout:
            logger.error(f"Another {mode} instance is already running (PID: {pid})")
            logger.error(f"Kill it first or delete {lock_file}")
            return True
        else:
            # Stale lock file - process not running
            logger.warning(f"Removing stale lock file (PID {pid} not running)")
            lock_file.unlink()
            return False
    except Exception as e:
        logger.warning(f"Error checking lock file: {e}, removing it")
        try:
            lock_file.unlink()
        except:
            pass
        return False


def create_lock(lock_file: Path):
    """Create lock file with current PID."""
    LOCK_DIR.mkdir(exist_ok=True)
    with open(lock_file, 'w') as f:
        f.write(str(os.getpid()))
    logger.info(f"Created lock file: {lock_file} (PID: {os.getpid()})")


def remove_lock(lock_file: Path):
    """Remove lock file."""
    try:
        lock_file.unlink()
        logger.info(f"Removed lock file: {lock_file}")
    except Exception as e:
        logger.warning(f"Failed to remove lock file: {e}")


@click.group()
def cli():
    """Weather Trading Bot CLI."""
    pass


@cli.command()
def paper():
    """Run paper trading engine."""
    # Check for existing instance
    if check_instance_running(PAPER_LOCK, "paper"):
        sys.exit(1)
    
    # Create lock
    create_lock(PAPER_LOCK)
    
    logger.info("Starting paper trading mode")

    config = get_config()
    # Use paper-specific database
    db_path = config.get("paper.database", "data/paper_trading.db")
    db = Database(db_path)
    logger.info(f"Using database: {db_path}")

    engine = PaperTradingEngine(config, db)

    try:
        asyncio.run(engine.run())
    except KeyboardInterrupt:
        logger.info("Shutdown requested")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise
    finally:
        remove_lock(PAPER_LOCK)


@cli.command()
def live():
    """Run live trading engine (real money!)."""
    # Check for existing instance
    if check_instance_running(LIVE_LOCK, "live"):
        sys.exit(1)
    
    # Create lock
    create_lock(LIVE_LOCK)
    
    logger.info("Starting live trading mode")
    
    # Import here to avoid issues if py-clob-client not installed
    try:
        from .execution.live_trade import LiveTradingEngine
    except ImportError as e:
        logger.error(f"Live trading requires py-clob-client: {e}")
        logger.error("Install with: pip install py-clob-client")
        remove_lock(LIVE_LOCK)
        sys.exit(1)

    config = get_config()
    # Use LIVE-specific database (separate from paper)
    db_path = config.get("live.database", "data/live_trading.db")
    db = Database(db_path)
    logger.info(f"Using database: {db_path}")

    try:
        engine = LiveTradingEngine(config, db)
    except RuntimeError as e:
        # Pre-live gate failed
        logger.error(str(e))
        remove_lock(LIVE_LOCK)
        sys.exit(1)
    except Exception as e:
        logger.error(f"Failed to initialize live trading: {e}")
        remove_lock(LIVE_LOCK)
        sys.exit(1)

    try:
        asyncio.run(engine.run())
    except KeyboardInterrupt:
        logger.info("Shutdown requested")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise
    finally:
        remove_lock(LIVE_LOCK)


@cli.command()
@click.option("--live", is_flag=True, help="Show live positions instead of paper")
def positions(live):
    """Show current positions."""
    logger.info("Fetching positions...")

    async def _positions():
        config = get_config()
        # Use correct database based on mode
        if live:
            db_path = config.get("live.database", "data/live_trading.db")
        else:
            db_path = config.get("paper.database", "data/paper_trading.db")
        db = Database(db_path)
        
        open_trades = await db.get_open_trades()
        closed_trades = await db.get_closed_trades()
        
        exposure = await db.get_current_exposure()
        total_pnl = await db.get_total_realized_pnl()
        
        print("\n" + "="*60)
        print("WEATHER ALGO POSITIONS")
        print("="*60)
        
        print(f"\nSUMMARY")
        print(f"  Open positions:  {len(open_trades)}")
        print(f"  Closed positions: {len(closed_trades)}")
        print(f"  Current exposure: ${exposure:.2f}")
        print(f"  Realized P&L:     ${total_pnl:+.2f}")
        
        if open_trades:
            print(f"\nOPEN POSITIONS ({len(open_trades)})")
            for t in open_trades:
                print(f"  * {t['direction']} {t['bracket_title']}")
                print(f"    Entry: ${t['entry_price']:.4f} | Size: ${t['quantity']:.2f}")
                if t.get('shares'):
                    print(f"    Shares: {t['shares']:.2f}")
        
        print("\n" + "="*60)

    asyncio.run(_positions())


@cli.command()
def sync():
    """Sync positions with Polymarket (live trading only)."""
    logger.info("Syncing positions with chain...")

    async def _sync():
        try:
            from .execution.polymarket_client import PolymarketClient
        except ImportError:
            logger.error("py-clob-client required. Install with: pip install py-clob-client")
            return
        
        config = get_config()
        # Sync is for live trading only
        db = Database(config.get("live.database", "data/live_trading.db"))
        
        # Get token IDs from DB
        token_ids = await db.get_all_token_ids()
        
        if not token_ids:
            logger.info("No token positions to sync")
            return
        
        # Initialize client
        try:
            client = PolymarketClient()
        except Exception as e:
            logger.error(f"Failed to initialize Polymarket client: {e}")
            return
        
        # Query balances
        balances = await client.get_positions_by_tokens(token_ids)
        
        print("\n📊 ON-CHAIN TOKEN BALANCES")
        for token_id, balance in balances.items():
            print(f"  {token_id[:16]}...: {balance:.2f} shares")
        
        if not balances:
            print("  (no balances found)")

    asyncio.run(_sync())


@cli.command()
@click.option("--city", default=None, help="Specific city to scan")
def scan(city):
    """Run one-off market scan."""
    logger.info("Running one-off market scan")

    async def _scan():
        config = get_config()
        db = Database(config.get("paper.database", "data/paper_trading.db"))

        # Fetch markets
        markets = await polymarket_api.fetch_active_markets()

        if not markets:
            logger.warning("No active markets found")
            return

        logger.info(f"Found {len(markets)} active markets")

        # Filter by city if specified
        if city:
            markets = [m for m in markets if m.city.lower() == city.lower()]
            logger.info(f"Filtered to {len(markets)} markets for {city}")

        # Get weather config
        weights = config.get("weather.ensemble_weights", {"ecmwf": 0.5, "gfs": 0.3, "nws": 0.2})
        uncertainty_floor_multi = config.get("weather.uncertainty_floor_multi", 1.5)
        uncertainty_floor_single = config.get("weather.uncertainty_floor_single", 2.5)
        cities = config.get_all_cities()
        
        # Filter out blacklisted cities
        blacklisted_cities = config.get("blacklist.cities", [])
        if blacklisted_cities:
            original_count = len(markets)
            markets = [m for m in markets if m.city.lower() not in [c.lower() for c in blacklisted_cities]]
            if len(markets) < original_count:
                logger.info(f"Filtered out {original_count - len(markets)} markets from blacklisted cities: {blacklisted_cities}")
        
        # Filter by lead-time whitelists (2026-02-17)
        two_day_whitelist = [c.lower() for c in config.get("whitelists.two_day", [])]
        one_day_whitelist = [c.lower() for c in config.get("whitelists.one_day", [])]
        
        if two_day_whitelist or one_day_whitelist:
            now = datetime.now(timezone.utc)
            filtered_markets = []
            for m in markets:
                city_lower = m.city.lower()
                # Calculate lead time in hours
                target = m.target_date if m.target_date.tzinfo else m.target_date.replace(tzinfo=timezone.utc)
                lead_hours = (target - now).total_seconds() / 3600
                
                # Check whitelist based on lead time
                if lead_hours > 24:
                    # 2-day trade - must be in 2-day whitelist
                    if city_lower in two_day_whitelist:
                        filtered_markets.append(m)
                    else:
                        logger.debug(f"Skipping {m.city} ({lead_hours:.0f}h out) - not in 2-day whitelist")
                else:
                    # 1-day trade - must be in 1-day whitelist
                    if city_lower in one_day_whitelist:
                        filtered_markets.append(m)
                    else:
                        logger.debug(f"Skipping {m.city} ({lead_hours:.0f}h out) - not in 1-day whitelist")
            
            if len(filtered_markets) < len(markets):
                logger.info(f"Lead-time filter: {len(markets)} -> {len(filtered_markets)} markets")
            markets = filtered_markets

        # Scan each market
        for market in markets:
            try:
                logger.info(f"\nMarket: {market.title}")
                logger.info(f"City: {market.city}, Target: {market.target_date.date()}")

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

                logger.info(f"Forecast: {forecast.high_temp_c:.1f}±{forecast.uncertainty_c:.1f}°C "
                           f"(sources: {forecast.source})")

                # Calculate edge (city-specific thresholds)
                signals = edge_calculator.calculate_market_edge(
                    forecast, market,
                    min_edge=config.get("trading.min_edge", 0.07),
                    convergence_threshold=config.get("trading.convergence_filter", 0.92),
                    city=market.city
                )

                if signals:
                    logger.info(f"Found {len(signals)} signals")

                    # Apply strategy
                    strategy_params = config.get("strategy.params", {})
                    distance_range = tuple(strategy_params.get("distance_from_forecast", [2, 4]))
                    no_price_range = tuple(strategy_params.get("no_price_range", [0.70, 0.90]))

                    opportunities = conservative_no.find_conservative_no_opportunities(
                        forecast, market, signals,
                        distance_range, no_price_range
                    )

                    if opportunities:
                        logger.info(f"\n{len(opportunities)} trading opportunities:")
                        for sig in opportunities:
                            logger.info(f"  {sig.direction} {sig.bracket_title}: "
                                       f"edge={sig.effective_edge:.2%}, "
                                       f"forecast_prob={sig.forecast_prob:.2%}, "
                                       f"market_price={sig.market_price:.2%}")
                    else:
                        logger.info("No opportunities after strategy filter")
                else:
                    logger.info("No signals found")

            except Exception as e:
                logger.error(f"Error processing market: {e}")
                continue

    asyncio.run(_scan())


@cli.command()
@click.option("--days", default=30, help="Number of days to analyze")
@click.option("--live", is_flag=True, help="Show live trading accuracy instead of paper")
def accuracy(days, live):
    """Show forecast accuracy statistics."""
    logger.info(f"Analyzing forecast accuracy for last {days} days")

    async def _accuracy():
        config = get_config()
        if live:
            db_path = config.get("live.database", "data/live_trading.db")
        else:
            db_path = config.get("paper.database", "data/paper_trading.db")
        db = Database(db_path)

        stats = await db.get_forecast_accuracy_stats()

        if not stats or stats["overall"]["count"] == 0:
            logger.info("No forecast accuracy data available")
            return

        # Overall
        logger.info("\nOverall Statistics:")
        logger.info(f"  Forecasts: {stats['overall']['count']}")
        logger.info(f"  MAE: {stats['overall']['mae']:.2f}°C")
        logger.info(f"  Bias: {stats['overall']['bias']:+.2f}°C")

        # By city
        if stats["by_city"]:
            logger.info("\nBy City:")
            for city_stats in stats["by_city"]:
                logger.info(f"  {city_stats['city']}: "
                           f"MAE={city_stats['mae']:.2f}°C, "
                           f"Bias={city_stats['bias']:+.2f}°C, "
                           f"n={city_stats['count']}")

        # By source
        if stats["by_source"]:
            logger.info("\nBy Source:")
            for source_stats in stats["by_source"]:
                logger.info(f"  {source_stats['source']}: "
                           f"MAE={source_stats['mae']:.2f}°C, "
                           f"Bias={source_stats['bias']:+.2f}°C, "
                           f"n={source_stats['count']}")

    asyncio.run(_accuracy())


@cli.command()
@click.option("--live", is_flag=True, help="Show live trading status instead of paper")
def status(live):
    """Show current positions and P&L."""
    logger.info("Retrieving current status")

    async def _status():
        config = get_config()
        # Use correct database based on mode
        if live:
            db_path = config.get("live.database", "data/live_trading.db")
        else:
            db_path = config.get("paper.database", "data/paper_trading.db")
        db = Database(db_path)
        logger.info(f"Using database: {db_path}")

        # Get open trades
        open_trades = await db.get_open_trades()

        # Get recent closed trades
        closed_trades = await db.get_trade_history(days=7)
        closed_trades = [t for t in closed_trades if t["status"] == "closed"]

        # Calculate stats
        total_exposure = sum(t["quantity"] for t in open_trades)
        total_pnl = sum(t.get("realized_pnl", 0) for t in closed_trades if t.get("realized_pnl") is not None)

        # Display
        logger.info(f"\nOpen Positions: {len(open_trades)}")
        logger.info(f"Total Exposure: ${total_exposure:.2f}")

        if open_trades:
            for trade in open_trades:
                logger.info(f"  {trade['direction']} {trade['bracket_title']}: "
                           f"${trade['quantity']:.2f} @ {trade['entry_price']:.3f}")

        logger.info(f"\nClosed Positions (last 7 days): {len(closed_trades)}")
        logger.info(f"Total P&L: ${total_pnl:.2f}")

        if closed_trades:
            # Top winners
            closed_sorted = sorted(closed_trades, key=lambda t: t.get("realized_pnl", 0), reverse=True)
            logger.info(f"\nTop Winners:")
            for trade in closed_sorted[:5]:
                pnl = trade.get("realized_pnl", 0)
                logger.info(f"  {trade['bracket_title']}: ${pnl:.2f}")

    asyncio.run(_status())


@cli.command()
@click.option("--date", default=None, help="Date to generate summary for (YYYY-MM-DD)")
@click.option("--live", is_flag=True, help="Show live trading summary instead of paper")
def summary(date, live):
    """Generate daily summary report."""
    if date:
        date_obj = datetime.strptime(date, "%Y-%m-%d").date()
    else:
        date_obj = datetime.utcnow().date()

    logger.info(f"Generating daily summary for {date_obj}")

    async def _summary():
        config = get_config()
        if live:
            db_path = config.get("live.database", "data/live_trading.db")
        else:
            db_path = config.get("paper.database", "data/paper_trading.db")
        db = Database(db_path)

        report = await daily_summary.generate_daily_summary(db, date_obj)
        print("\n" + report)

    asyncio.run(_summary())


@cli.command()
@click.option("--confirm", is_flag=True, help="Confirm clearing all positions")
@click.option("--live", is_flag=True, help="Clear live trading database instead of paper")
def clear(confirm, live):
    """Clear all positions from database.
    
    WARNING: This will delete all open and closed position records.
    Use this to restart position tracking from scratch.
    """
    mode = "LIVE" if live else "PAPER"
    if not confirm:
        logger.warning(f"This will delete ALL {mode} position records (open and closed).")
        logger.warning("Run with --confirm to proceed.")
        return

    logger.info(f"Clearing all positions from {mode} database")

    async def _clear():
        config = get_config()
        if live:
            db_path = config.get("live.database", "data/live_trading.db")
        else:
            db_path = config.get("paper.database", "data/paper_trading.db")
        db = Database(db_path)

        result = await db.clear_all_positions()
        
        logger.info(f"Cleared {result['open_cleared']} open positions")
        logger.info(f"Cleared {result['closed_cleared']} closed positions")
        logger.info("Position tracking reset. Run 'paper' to start fresh.")

    asyncio.run(_clear())


@cli.command("confirm-trade")
def confirm_trade():
    """Confirm the pending first live trade.
    
    Use this when running in headless mode and the bot requests
    confirmation via Discord.
    """
    import json
    from pathlib import Path
    
    confirm_file = Path("data/pending_trade_confirm.json")
    
    if not confirm_file.exists():
        logger.warning("No pending trade confirmation found.")
        return
    
    try:
        data = json.loads(confirm_file.read_text())
        
        if data.get("status") != "pending":
            logger.warning(f"Trade status is '{data.get('status')}', not pending.")
            return
        
        trade = data.get("trade", {})
        print("\n" + "="*60)
        print("⚠️  CONFIRMING FIRST LIVE TRADE")
        print("="*60)
        print(f"  Action:  {trade.get('direction')}")
        print(f"  Market:  {trade.get('market')}")
        print(f"  Token:   {trade.get('token_side')}")
        print(f"  Shares:  {trade.get('shares')}")
        print(f"  Price:   ${trade.get('price')}")
        print(f"  Total:   ${trade.get('total_usd')}")
        print(f"  Edge:    {trade.get('edge')}")
        print("="*60)
        
        confirm = input("\nType YES to confirm this trade: ")
        if confirm.strip().upper() == "YES":
            data["status"] = "confirmed"
            confirm_file.write_text(json.dumps(data, indent=2))
            logger.info("✅ Trade confirmed! Bot will execute.")
        else:
            logger.warning("Confirmation cancelled.")
            
    except Exception as e:
        logger.error(f"Error reading confirmation file: {e}")


@cli.command("abort-trade")
def abort_trade():
    """Abort the pending first live trade.
    
    Use this when running in headless mode to cancel a trade
    that's waiting for confirmation.
    """
    import json
    from pathlib import Path
    
    confirm_file = Path("data/pending_trade_confirm.json")
    
    if not confirm_file.exists():
        logger.warning("No pending trade confirmation found.")
        return
    
    try:
        data = json.loads(confirm_file.read_text())
        data["status"] = "aborted"
        confirm_file.write_text(json.dumps(data, indent=2))
        logger.info("❌ Trade aborted. Bot will skip this trade.")
    except Exception as e:
        logger.error(f"Error: {e}")


if __name__ == "__main__":
    cli()
