"""Database layer for weather trading bot."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import aiosqlite
from loguru import logger

from .models import Forecast, Market, Trade


class Database:
    """SQLite database manager."""

    def __init__(self, db_path: str = "data/trading.db"):
        """Initialize database."""
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._create_tables()

    def _create_tables(self):
        """Create database tables if they don't exist."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Forecasts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS forecasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                city TEXT NOT NULL,
                target_date TEXT NOT NULL,
                source TEXT NOT NULL,
                high_temp_c REAL NOT NULL,
                uncertainty_c REAL NOT NULL,
                raw_models TEXT
            )
        """)

        # Market snapshots table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS market_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                market_id TEXT NOT NULL,
                city TEXT NOT NULL,
                target_date TEXT NOT NULL,
                brackets TEXT NOT NULL,
                prices TEXT NOT NULL
            )
        """)

        # Trades table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                trade_id TEXT PRIMARY KEY,
                market_id TEXT NOT NULL,
                bracket_id TEXT NOT NULL,
                bracket_title TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry_price REAL NOT NULL,
                quantity REAL NOT NULL,
                timestamp TEXT NOT NULL,
                status TEXT NOT NULL,
                signal_data TEXT,
                exit_price REAL,
                exit_time TEXT,
                realized_pnl REAL,
                clob_token_id TEXT,
                yes_token_id TEXT,
                no_token_id TEXT,
                shares REAL,
                entry_cost_usd REAL,
                spread_at_entry REAL
            )
        """)
        
        # Migrate existing tables - add new columns if they don't exist
        try:
            cursor.execute("ALTER TABLE trades ADD COLUMN shares REAL")
        except sqlite3.OperationalError:
            pass  # Column already exists
        try:
            cursor.execute("ALTER TABLE trades ADD COLUMN entry_cost_usd REAL")
        except sqlite3.OperationalError:
            pass  # Column already exists
        try:
            cursor.execute("ALTER TABLE trades ADD COLUMN spread_at_entry REAL")
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        # Orders table (for live trading)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                trade_id TEXT,
                token_id TEXT NOT NULL,
                side TEXT NOT NULL,
                size_shares REAL NOT NULL,
                price REAL NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                filled_at TEXT,
                filled_shares REAL,
                filled_price REAL,
                error_message TEXT,
                FOREIGN KEY (trade_id) REFERENCES trades(trade_id)
            )
        """)

        # Forecast vs actual table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS forecast_vs_actual (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                date TEXT NOT NULL,
                forecast_temp_c REAL NOT NULL,
                actual_temp_c REAL NOT NULL,
                source TEXT NOT NULL,
                error_c REAL NOT NULL,
                timestamp TEXT NOT NULL
            )
        """)

        # Create indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_forecasts_city_date ON forecasts(city, target_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_forecast_vs_actual_city ON forecast_vs_actual(city)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_trade_id ON orders(trade_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")

        conn.commit()
        conn.close()
        logger.info(f"Database initialized at {self.db_path}")

    async def insert_forecast(self, forecast: Forecast):
        """Insert forecast record."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO forecasts (timestamp, city, target_date, source, high_temp_c, uncertainty_c, raw_models)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                forecast.timestamp.isoformat(),
                forecast.city,
                forecast.target_date.isoformat(),
                forecast.source,
                forecast.high_temp_c,
                forecast.uncertainty_c,
                json.dumps(forecast.raw_models) if forecast.raw_models else None
            ))
            await db.commit()

    async def insert_market_snapshot(self, market: Market, timestamp: datetime):
        """Insert market snapshot."""
        brackets_data = [
            {
                "bracket_id": b.bracket_id,
                "title": b.title,
                "type": b.bracket_type.value,
                "min_temp": b.min_temp,
                "max_temp": b.max_temp,
                "temp_unit": b.temp_unit
            }
            for b in market.brackets
        ]
        prices_data = {b.bracket_id: b.current_price for b in market.brackets if b.current_price is not None}

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO market_snapshots (timestamp, market_id, city, target_date, brackets, prices)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                timestamp.isoformat(),
                market.market_id,
                market.city,
                market.target_date.isoformat(),
                json.dumps(brackets_data),
                json.dumps(prices_data)
            ))
            await db.commit()

    async def insert_trade(self, trade: Trade):
        """Insert trade record."""
        async with aiosqlite.connect(self.db_path) as db:
            signal_data = {
                "forecast_prob": trade.signal.forecast_prob,
                "market_price": trade.signal.market_price,
                "raw_edge": trade.signal.raw_edge,
                "effective_edge": trade.signal.effective_edge,
                "source": trade.signal.source
            }

            await db.execute("""
                INSERT INTO trades (trade_id, market_id, bracket_id, bracket_title, direction,
                                    entry_price, quantity, timestamp, status, signal_data,
                                    shares, entry_cost_usd, clob_token_id, yes_token_id, no_token_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trade.trade_id,
                trade.market_id,
                trade.bracket_id,
                trade.bracket_title,
                trade.direction,
                trade.entry_price,
                trade.quantity,
                trade.timestamp.isoformat(),
                trade.status,
                json.dumps(signal_data),
                trade.shares,
                trade.entry_cost_usd,
                trade.token_id,
                trade.signal.yes_token_id if trade.signal else None,
                trade.signal.no_token_id if trade.signal else None
            ))
            await db.commit()

    async def update_trade_exit(self, trade_id: str, exit_price: float, exit_time: datetime, realized_pnl: float):
        """Update trade with exit information."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE trades
                SET status = 'closed', exit_price = ?, exit_time = ?, realized_pnl = ?
                WHERE trade_id = ?
            """, (exit_price, exit_time.isoformat(), realized_pnl, trade_id))
            await db.commit()

    async def update_trade_shares(self, trade_id: str, shares: float):
        """Update trade shares to match chain (auto-correction).
        
        Also updates quantity (USD value) based on entry price.
        """
        async with aiosqlite.connect(self.db_path) as db:
            # Get entry price to recalculate quantity
            cursor = await db.execute(
                "SELECT entry_price FROM trades WHERE trade_id = ?",
                (trade_id,)
            )
            row = await cursor.fetchone()
            if row:
                entry_price = row[0]
                new_quantity = shares * entry_price
                
                await db.execute("""
                    UPDATE trades
                    SET shares = ?, quantity = ?
                    WHERE trade_id = ?
                """, (shares, new_quantity, trade_id))
                await db.commit()
                logger.info(f"Updated trade {trade_id}: shares={shares:.2f}, quantity=${new_quantity:.2f}")

    async def insert_forecast_vs_actual(self, city: str, date: datetime, forecast_temp_c: float,
                                        actual_temp_c: float, source: str):
        """Insert forecast vs actual record."""
        error_c = abs(forecast_temp_c - actual_temp_c)

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO forecast_vs_actual (city, date, forecast_temp_c, actual_temp_c, source, error_c, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                city,
                date.isoformat(),
                forecast_temp_c,
                actual_temp_c,
                source,
                error_c,
                datetime.utcnow().isoformat()
            ))
            await db.commit()

    async def get_recent_forecasts(self, city: str, hours: int = 24) -> List[Dict]:
        """Get recent forecasts for a city."""
        cutoff = datetime.utcnow() - timedelta(hours=hours)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM forecasts
                WHERE city = ? AND timestamp >= ?
                ORDER BY timestamp DESC
            """, (city, cutoff.isoformat())) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_trade_history(self, days: int = 7) -> List[Dict]:
        """Get trade history."""
        cutoff = datetime.utcnow() - timedelta(days=days)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades
                WHERE timestamp >= ?
                ORDER BY timestamp DESC
            """, (cutoff.isoformat(),)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_open_trades(self) -> List[Dict]:
        """Get all open trades."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades
                WHERE status = 'open'
                ORDER BY timestamp DESC
            """) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_closed_trades(self) -> List[Dict]:
        """Get all closed trades."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades
                WHERE status = 'closed'
                ORDER BY timestamp DESC
            """) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_current_exposure(self) -> float:
        """Get current total exposure from open trades.
        
        Uses shares * entry_price for accuracy, falls back to quantity.
        """
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("""
                SELECT COALESCE(SUM(
                    CASE 
                        WHEN shares IS NOT NULL AND shares > 0 AND entry_price IS NOT NULL AND entry_price > 0
                        THEN shares * entry_price
                        ELSE COALESCE(quantity, 0)
                    END
                ), 0) as total_exposure
                FROM trades
                WHERE status = 'open'
            """) as cursor:
                row = await cursor.fetchone()
                return float(row[0]) if row else 0.0

    async def get_total_realized_pnl(self) -> float:
        """Get total realized P&L from closed trades."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("""
                SELECT COALESCE(SUM(realized_pnl), 0) as total_pnl
                FROM trades
                WHERE status = 'closed' AND realized_pnl IS NOT NULL
            """) as cursor:
                row = await cursor.fetchone()
                return float(row[0]) if row else 0.0

    async def get_open_bracket_ids(self) -> set:
        """Get set of bracket IDs with open positions."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("""
                SELECT bracket_id FROM trades WHERE status = 'open'
            """) as cursor:
                rows = await cursor.fetchall()
                return {row[0] for row in rows}

    async def clear_all_positions(self) -> Dict:
        """Clear all positions from database. Returns count of cleared trades."""
        async with aiosqlite.connect(self.db_path) as db:
            # Get counts before clearing
            async with db.execute("SELECT COUNT(*) FROM trades WHERE status = 'open'") as cursor:
                open_count = (await cursor.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM trades WHERE status = 'closed'") as cursor:
                closed_count = (await cursor.fetchone())[0]
            
            # Delete all trades
            await db.execute("DELETE FROM trades")
            await db.commit()
            
            return {"open_cleared": open_count, "closed_cleared": closed_count}

    async def get_forecast_accuracy_stats(self) -> Dict:
        """Get forecast accuracy statistics."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            # Overall stats
            async with db.execute("""
                SELECT
                    COUNT(*) as count,
                    AVG(error_c) as mae,
                    AVG(forecast_temp_c - actual_temp_c) as bias
                FROM forecast_vs_actual
            """) as cursor:
                overall = dict(await cursor.fetchone())

            # By city
            async with db.execute("""
                SELECT
                    city,
                    COUNT(*) as count,
                    AVG(error_c) as mae,
                    AVG(forecast_temp_c - actual_temp_c) as bias
                FROM forecast_vs_actual
                GROUP BY city
            """) as cursor:
                by_city = [dict(row) for row in await cursor.fetchall()]

            # By source
            async with db.execute("""
                SELECT
                    source,
                    COUNT(*) as count,
                    AVG(error_c) as mae,
                    AVG(forecast_temp_c - actual_temp_c) as bias
                FROM forecast_vs_actual
                GROUP BY source
            """) as cursor:
                by_source = [dict(row) for row in await cursor.fetchall()]

            return {
                "overall": overall,
                "by_city": by_city,
                "by_source": by_source
            }

    # =========================================================================
    # LIVE TRADING METHODS
    # =========================================================================

    async def insert_trade_live(
        self,
        trade_id: str,
        market_id: str,
        bracket_id: str,
        bracket_title: str,
        direction: str,
        entry_price: float,
        quantity: float,
        shares: float,
        timestamp: datetime,
        clob_token_id: str,
        yes_token_id: str,
        no_token_id: str,
        signal_data: Optional[Dict] = None,
    ):
        """Insert trade record with live trading fields.

        2026-02-17: Fixed to populate entry_cost_usd = shares * entry_price
        """
        # Calculate entry_cost_usd from shares and entry_price
        entry_cost_usd = shares * entry_price if shares and entry_price else quantity

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO trades (
                    trade_id, market_id, bracket_id, bracket_title, direction,
                    entry_price, quantity, timestamp, status, signal_data,
                    clob_token_id, yes_token_id, no_token_id, shares, entry_cost_usd
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)
            """, (
                trade_id,
                market_id,
                bracket_id,
                bracket_title,
                direction,
                entry_price,
                quantity,
                timestamp.isoformat(),
                json.dumps(signal_data) if signal_data else None,
                clob_token_id,
                yes_token_id,
                no_token_id,
                shares,
                entry_cost_usd,
            ))
            await db.commit()

    async def insert_order(
        self,
        order_id: str,
        trade_id: Optional[str],
        token_id: str,
        side: str,
        size_shares: float,
        price: float,
        status: str = "pending",
    ):
        """Insert order record."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO orders (
                    order_id, trade_id, token_id, side, size_shares,
                    price, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                order_id,
                trade_id,
                token_id,
                side,
                size_shares,
                price,
                status,
                datetime.utcnow().isoformat(),
            ))
            await db.commit()

    async def update_order_filled(
        self,
        order_id: str,
        filled_shares: float,
        filled_price: float,
    ):
        """Update order with fill information."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE orders
                SET status = 'filled', filled_at = ?, filled_shares = ?, filled_price = ?
                WHERE order_id = ?
            """, (datetime.utcnow().isoformat(), filled_shares, filled_price, order_id))
            await db.commit()

    async def update_order_failed(self, order_id: str, error_message: str):
        """Update order with failure information."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE orders SET status = 'failed', error_message = ?
                WHERE order_id = ?
            """, (error_message, order_id))
            await db.commit()

    async def update_order_cancelled(self, order_id: str):
        """Mark order as cancelled."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE orders SET status = 'cancelled'
                WHERE order_id = ?
            """, (order_id,))
            await db.commit()

    async def get_open_trades_with_tokens(self) -> List[Dict]:
        """Get open trades with token IDs for live position sync."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades
                WHERE status = 'open' AND clob_token_id IS NOT NULL
            """) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_all_token_ids(self, open_only: bool = True) -> List[str]:
        """Get all unique token IDs.
        
        Args:
            open_only: If True, only return tokens from open positions.
                       If False, return all tokens (for chain verification).
        """
        async with aiosqlite.connect(self.db_path) as db:
            if open_only:
                query = """
                    SELECT DISTINCT clob_token_id FROM trades
                    WHERE status = 'open' AND clob_token_id IS NOT NULL
                """
            else:
                # Get ALL tokens so we can verify chain state
                query = """
                    SELECT DISTINCT clob_token_id FROM trades
                    WHERE clob_token_id IS NOT NULL
                """
            async with db.execute(query) as cursor:
                rows = await cursor.fetchall()
                return [row[0] for row in rows if row[0]]
    
    async def get_all_trades_with_tokens(self) -> List[Dict]:
        """Get ALL trades (including resolved) with token IDs.
        
        Used for token_id -> metadata lookup.
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades WHERE clob_token_id IS NOT NULL
            """) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    # =========================================================================
    # RESOLUTION TRACKING METHODS
    # =========================================================================

    async def update_trade_resolved(
        self,
        trade_id: str,
        status: str,
        pnl: float,
        resolved_at: Optional[datetime] = None,
    ):
        """Update trade with resolution status.
        
        Args:
            trade_id: Trade ID to update
            status: New status ('resolved_won', 'resolved_lost', 'redeemed')
            pnl: Realized P&L from resolution
            resolved_at: When the market resolved
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE trades
                SET status = ?, realized_pnl = ?, exit_time = ?
                WHERE trade_id = ?
            """, (
                status,
                pnl,
                (resolved_at or datetime.utcnow()).isoformat(),
                trade_id,
            ))
            await db.commit()
            logger.info(f"Trade {trade_id} marked as {status} with P&L ${pnl:+.2f}")

    async def get_trades_by_status(self, status: str) -> List[Dict]:
        """Get trades by status.
        
        Args:
            status: Status to filter by (e.g., 'resolved_won', 'resolved_lost')
            
        Returns:
            List of trade dicts
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM trades
                WHERE status = ?
                ORDER BY timestamp DESC
            """, (status,)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_unredeemed_wins(self) -> List[Dict]:
        """Get winning trades that haven't been redeemed yet.
        
        Returns:
            List of trade dicts with status='resolved_won'
        """
        return await self.get_trades_by_status("resolved_won")

    async def mark_trade_redeemed(self, trade_id: str):
        """Mark a winning trade as redeemed.
        
        Args:
            trade_id: Trade ID to mark as redeemed
        """
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                UPDATE trades
                SET status = 'redeemed'
                WHERE trade_id = ? AND status = 'resolved_won'
            """, (trade_id,))
            await db.commit()
            logger.info(f"Trade {trade_id} marked as redeemed")

    async def get_resolution_summary(self) -> Dict:
        """Get summary of resolved trades.
        
        Returns:
            Dict with counts and totals for each resolution status
        """
        async with aiosqlite.connect(self.db_path) as db:
            result = {
                "open": 0,
                "resolved_won": 0,
                "resolved_lost": 0,
                "redeemed": 0,
                "total_pnl": 0.0,
                "unredeemed_value": 0.0,
            }
            
            # Get counts by status
            async with db.execute("""
                SELECT status, COUNT(*) as cnt, 
                       COALESCE(SUM(realized_pnl), 0) as total_pnl,
                       COALESCE(SUM(shares), 0) as total_shares
                FROM trades
                GROUP BY status
            """) as cursor:
                rows = await cursor.fetchall()
                for row in rows:
                    status, cnt, pnl, shares = row
                    if status in result:
                        result[status] = cnt
                    result["total_pnl"] += pnl or 0
                    
                    # Unredeemed value = shares * $1 for resolved_won
                    if status == "resolved_won":
                        result["unredeemed_value"] = (shares or 0) * 1.0
            
            return result
