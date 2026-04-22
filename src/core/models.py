"""Data models for weather trading bot."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple


class BracketType(Enum):
    """Temperature bracket types."""
    RANGE = "range"  # e.g., "24-25°F"
    LOWER_UNBOUNDED = "lower_unbounded"  # e.g., "7°C or below"
    UPPER_UNBOUNDED = "upper_unbounded"  # e.g., "34°F or higher"
    SINGLE_DEGREE = "single_degree"  # e.g., "8°C"


@dataclass
class Bracket:
    """Temperature bracket."""
    title: str
    bracket_type: BracketType
    min_temp: float
    max_temp: float
    temp_unit: str  # 'F' or 'C'
    bracket_id: Optional[str] = None
    current_price: Optional[float] = None  # YES price from API (may be stale)
    # Token IDs for live trading
    yes_token_id: Optional[str] = None
    no_token_id: Optional[str] = None
    # CLOB order book prices (actual execution prices)
    # YES and NO are INDEPENDENT order books - do NOT derive one from the other!
    yes_ask: Optional[float] = None  # Price to BUY YES
    yes_bid: Optional[float] = None  # Price to SELL YES
    no_ask: Optional[float] = None   # Price to BUY NO
    no_bid: Optional[float] = None   # Price to SELL NO
    
    @property
    def spread(self) -> Optional[float]:
        """Calculate total spread (yes_ask + no_ask - 1.0)."""
        if self.yes_ask is not None and self.no_ask is not None:
            return self.yes_ask + self.no_ask - 1.0
        return None

    def to_celsius(self) -> Tuple[float, float]:
        """Convert bracket bounds to Celsius if needed.

        Critical Bug Fix #1: All probability calculations must be in Celsius.
        """
        if self.temp_unit == 'C':
            return self.min_temp, self.max_temp
        else:  # Fahrenheit
            min_c = (self.min_temp - 32) * 5/9 if self.min_temp != float('-inf') else float('-inf')
            max_c = (self.max_temp - 32) * 5/9 if self.max_temp != float('inf') else float('inf')
            return min_c, max_c


@dataclass
class Market:
    """Polymarket weather market."""
    market_id: str
    title: str
    city: str
    target_date: datetime
    brackets: List[Bracket]
    close_time: Optional[datetime] = None
    liquidity: Optional[float] = None


@dataclass
class Forecast:
    """Weather forecast with uncertainty."""
    city: str
    target_date: datetime
    source: str
    high_temp_c: float  # Always in Celsius
    uncertainty_c: float = 2.0  # Safe default - fail conservative, not catastrophic
    timestamp: datetime = None
    raw_models: Optional[List[Dict]] = None
    is_primary_provider: bool = True  # False = fallback/ensemble data


@dataclass
class Signal:
    """Trading signal."""
    market_id: str
    bracket_id: str
    bracket_title: str
    direction: str  # 'BUY_YES' or 'BUY_NO'
    forecast_prob: float
    market_price: float
    raw_edge: float
    effective_edge: float
    forecast: Forecast
    timestamp: datetime
    source: str = "scheduled_scan"  # or "forecast_shift"
    # Token IDs for live trading (populated from Polymarket API)
    yes_token_id: Optional[str] = None
    no_token_id: Optional[str] = None
    sigma_used: float = 0.0  # Sigma used in probability calculation


@dataclass
class Trade:
    """Trade record."""
    trade_id: str
    market_id: str
    bracket_id: str
    bracket_title: str
    direction: str
    entry_price: float       # Actual price paid per share (from CLOB ask)
    quantity: float          # USD amount (kept for backward compatibility)
    timestamp: datetime
    signal: Signal
    status: str = "open"     # 'open', 'closed', 'cancelled'
    # New fields for accurate PnL tracking
    shares: Optional[float] = None         # Number of outcome tokens
    entry_cost_usd: Optional[float] = None # Total USD spent (= shares * entry_price)
    token_id: Optional[str] = None         # Token ID we're holding
    spread_at_entry: Optional[float] = None # yes_ask + no_ask - 1.0 at entry time


@dataclass
class Position:
    """Open position."""
    position_id: str
    trade: Trade
    current_price: Optional[float] = None
    unrealized_pnl: Optional[float] = None

    def update_price(self, new_price: float):
        """Update current price and calculate unrealized P&L."""
        self.current_price = new_price
        if self.trade.direction == "BUY_YES":
            self.unrealized_pnl = (new_price - self.trade.entry_price) * self.trade.quantity
        else:  # BUY_NO
            self.unrealized_pnl = (self.trade.entry_price - new_price) * self.trade.quantity


@dataclass
class ClosedPosition:
    """Closed position with realized P&L."""
    position: Position
    exit_price: float
    exit_time: datetime
    realized_pnl: float
    resolution_outcome: Optional[str] = None  # Which bracket won
