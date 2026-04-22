"""Execution engines for weather trading bot."""

from .paper_trade import PaperTradingEngine

# Live trading imports (may fail if py-clob-client not installed)
try:
    from .polymarket_client import PolymarketClient, OrderResult, CLOB_AVAILABLE
    from .order_manager import OrderManager, SpendingLedger
    from .live_trade import LiveTradingEngine
except ImportError:
    CLOB_AVAILABLE = False
    PolymarketClient = None
    OrderManager = None
    SpendingLedger = None
    LiveTradingEngine = None

__all__ = [
    "PaperTradingEngine",
    "PolymarketClient",
    "OrderResult",
    "OrderManager",
    "SpendingLedger",
    "LiveTradingEngine",
    "CLOB_AVAILABLE",
]
