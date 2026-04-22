"""API-first position manager.

2026-02-18: MAJOR UPDATE - Now uses Polymarket Data API as primary source.

Source of truth for current positions is ALWAYS the Data API/chain.
DB is only used for:
- Historical records (wins/losses/P&L)
- Mapping token_id -> bracket metadata (fallback)

NEVER use DB status='open' to determine current positions.
ALWAYS query Data API for actual positions.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional
from loguru import logger


@dataclass
class LivePosition:
    """A position as it exists on-chain."""
    token_id: str
    shares: float
    # Metadata (from Data API or DB lookup)
    bracket_title: Optional[str] = None
    bracket_id: Optional[str] = None
    market_id: Optional[str] = None
    direction: Optional[str] = None
    entry_price: Optional[float] = None
    current_price: Optional[float] = None
    entry_cost: Optional[float] = None
    current_value: Optional[float] = None
    trade_id: Optional[str] = None


class PositionManager:
    """Manages positions using Polymarket Data API as source of truth.
    
    2026-02-18: Updated to use Data API instead of individual token queries.
    This is faster (one API call) and more reliable (discovers ALL positions).
    
    Usage:
        pm = PositionManager(polymarket_client, database)
        
        # Get actual current positions (from Data API)
        positions = await pm.refresh_positions()
        
        # Check if we have a position in a specific market
        has_pos = await pm.has_position(bracket_id)
    """
    
    def __init__(self, client, db):
        """Initialize position manager.
        
        Args:
            client: PolymarketClient instance
            db: Database instance (for metadata lookup only)
        """
        self.client = client
        self.db = db
        
        # Cache of token_id -> metadata (loaded from DB)
        self._token_metadata: Dict[str, dict] = {}
        
        # Cache of current positions (refreshed from Data API)
        self._positions: Dict[str, LivePosition] = {}
        self._last_refresh: Optional[datetime] = None
    
    async def refresh_positions(self) -> List[LivePosition]:
        """Refresh positions from Polymarket Data API.
        
        2026-02-18: Now uses Data API instead of querying individual token balances.
        This discovers ALL positions including ones missing from DB.
        
        Returns:
            List of current positions with non-zero balances
        """
        logger.info("Refreshing positions from Data API...")
        
        # Load metadata cache from DB (for bracket_id mapping)
        await self._load_token_metadata()
        
        # Query Data API for ALL positions
        api_positions = await self.client.get_positions_from_data_api()
        
        if not api_positions:
            logger.info("No positions from Data API")
            self._positions = {}
            self._last_refresh = datetime.utcnow()
            return []
        
        # Build position list
        positions = []
        for p in api_positions:
            token_id = p.get("asset")
            shares = float(p.get("size", 0))
            
            if not token_id or shares < 0.01:
                continue
            
            # Get metadata from DB (for bracket_id) or use Data API data
            meta = self._token_metadata.get(token_id, {})
            
            # Data API provides: title, outcome, avgPrice, curPrice, currentValue
            pos = LivePosition(
                token_id=token_id,
                shares=shares,
                bracket_title=p.get("title") or meta.get("bracket_title"),
                bracket_id=meta.get("bracket_id"),  # DB only - Data API doesn't have this
                market_id=p.get("conditionId") or meta.get("market_id"),
                direction="BUY_NO" if p.get("outcome") == "No" else "BUY_YES",
                entry_price=float(p.get("avgPrice", 0)) or meta.get("entry_price"),
                current_price=float(p.get("curPrice", 0)),
                entry_cost=float(p.get("initialValue", 0)) or meta.get("quantity"),
                current_value=float(p.get("currentValue", 0)),
                trade_id=meta.get("trade_id"),
            )
            positions.append(pos)
            
            logger.debug(f"  Position: {pos.shares:.2f} shares of {pos.bracket_title or token_id[:20]}")
        
        # Update cache
        self._positions = {p.token_id: p for p in positions}
        self._last_refresh = datetime.utcnow()
        
        logger.info(f"Data API returned {len(positions)} active positions")
        
        # Sync DB with reality - mark missing/resolved positions
        await self._sync_db_with_data_api(api_positions)
        
        return positions
    
    async def _load_token_metadata(self):
        """Load token metadata from DB."""
        # Get all trades (including resolved) for metadata
        trades = await self.db.get_all_trades_with_tokens()
        
        self._token_metadata = {}
        for t in trades:
            token_id = t.get("clob_token_id")
            if token_id:
                self._token_metadata[token_id] = t
    
    async def _sync_db_with_data_api(self, api_positions: List[Dict]):
        """Sync DB status with Data API reality.
        
        2026-02-18: Updated to use Data API positions list.
        
        If DB shows 'open' but Data API shows no position, mark as resolved.
        """
        # Build set of token_ids that have positions
        api_token_ids = {p.get("asset") for p in api_positions if p.get("size", 0) > 0}
        
        # Get DB's view of open positions
        db_open = await self.db.get_open_trades_with_tokens()
        
        for trade in db_open:
            token_id = trade.get("clob_token_id")
            if not token_id:
                continue
            
            db_shares = trade.get("shares", 0) or 0
            
            if token_id not in api_token_ids and db_shares > 0.01:
                # DB thinks we have shares, Data API says we don't
                logger.warning(
                    f"Position resolved (not in Data API): {trade.get('bracket_title', token_id[:20])}"
                )
                await self.db.update_trade_resolved(
                    trade["trade_id"],
                    status="resolved_chain_sync",
                    pnl=0.0  # Unknown, just cleanup
                )
    
    def get_cached_positions(self) -> List[LivePosition]:
        """Get cached positions (from last refresh).
        
        NOTE: For real-time accuracy, call refresh_positions() first.
        """
        return list(self._positions.values())
    
    async def get_position_by_bracket(self, bracket_id: str) -> Optional[LivePosition]:
        """Check if we have a position in a specific bracket.
        
        Args:
            bracket_id: The bracket ID to check
            
        Returns:
            LivePosition if found, None otherwise
        """
        # Refresh if stale (> 5 min)
        if self._last_refresh is None or \
           (datetime.utcnow() - self._last_refresh).seconds > 300:
            await self.refresh_positions()
        
        for pos in self._positions.values():
            if pos.bracket_id == bracket_id:
                return pos
        return None
    
    async def has_position(self, bracket_id: str) -> bool:
        """Check if we have any position in a bracket."""
        pos = await self.get_position_by_bracket(bracket_id)
        return pos is not None
    
    async def get_total_exposure(self) -> float:
        """Get total exposure from Data API.
        
        2026-02-18: Uses Data API's initialValue (entry cost) as exposure.
        This is more accurate than our DB records.
        
        Falls back to shares * entry_price if initialValue unavailable.
        """
        if not self._positions:
            await self.refresh_positions()
        
        total = 0.0
        for p in self._positions.values():
            if p.entry_cost and p.entry_cost > 0:
                # Use entry cost from Data API (initialValue)
                total += p.entry_cost
            elif p.shares and p.entry_price:
                # Fallback: shares * entry price
                total += p.shares * p.entry_price
        return total
    
    async def get_total_value(self) -> float:
        """Get total current value from Data API.
        
        This is the current market value of all positions.
        """
        if not self._positions:
            await self.refresh_positions()
        
        total = 0.0
        for p in self._positions.values():
            if p.current_value and p.current_value > 0:
                total += p.current_value
            elif p.shares and p.current_price:
                total += p.shares * p.current_price
        return total
