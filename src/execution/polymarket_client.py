"""Polymarket CLOB API client for live trading.

Handles all interactions with the Polymarket CLOB (Central Limit Order Book).
"""

import asyncio
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from loguru import logger

try:
    from py_clob_client.client import ClobClient
    from py_clob_client.clob_types import OrderArgs, OrderType
    from py_clob_client.order_builder.constants import BUY, SELL
    CLOB_AVAILABLE = True
except ImportError:
    CLOB_AVAILABLE = False
    logger.warning("py-clob-client not installed. Live trading unavailable.")


@dataclass
class OrderResult:
    """Result of an order placement."""
    success: bool
    order_id: Optional[str] = None
    filled_shares: float = 0.0
    filled_price: float = 0.0
    error: Optional[str] = None


class PolymarketClient:
    """Polymarket CLOB API client for live trading.
    
    CRITICAL: CLOB uses SHARES, not USD.
    - To buy $100 of NO at $0.75: shares = 100 / 0.75 = 133.33 shares
    """

    def __init__(
        self,
        private_key: Optional[str] = None,
        rpc_url: Optional[str] = None,
        clob_host: str = "https://clob.polymarket.com",
        chain_id: int = 137,  # Polygon mainnet
    ):
        """Initialize Polymarket client.
        
        Args:
            private_key: Polygon wallet private key (or from env POLYGON_PRIVATE_KEY)
            rpc_url: Polygon RPC URL (or from env RPC_URL)
            clob_host: CLOB API endpoint
            chain_id: Chain ID (137 for Polygon mainnet)
        """
        if not CLOB_AVAILABLE:
            raise ImportError("py-clob-client required for live trading. Run: pip install py-clob-client")
        
        self.private_key = private_key or os.getenv("POLYGON_PRIVATE_KEY")
        self.rpc_url = rpc_url or os.getenv("RPC_URL", "https://polygon-rpc.com")
        self.clob_host = clob_host
        self.chain_id = chain_id
        
        if not self.private_key:
            raise ValueError("POLYGON_PRIVATE_KEY required for live trading")
        
        # Get signature type from env (default 0 = EOA)
        # 0 = EOA (direct wallet), 1 = POLY_PROXY (Magic Link), 2 = GNOSIS_SAFE (browser wallet)
        sig_type = int(os.getenv("POLY_SIGNATURE_TYPE", "0"))
        
        # For EOA wallets, derive funder address from private key
        # For proxy wallets, use POLY_FUNDER_ADDRESS env var
        funder = os.getenv("POLY_FUNDER_ADDRESS")
        if sig_type == 0 and not funder:
            # Derive wallet address from private key for EOA
            funder = self._derive_wallet_address(self.private_key)
            logger.info(f"Derived EOA wallet address: {funder}")
        
        # Initialize CLOB client with proper signature type
        self.client = ClobClient(
            host=self.clob_host,
            key=self.private_key,
            chain_id=self.chain_id,
            signature_type=sig_type,
            funder=funder,
        )
        
        logger.info(f"CLOB client: sig_type={sig_type}, funder={funder[:10]}...{funder[-6:] if funder else 'None'}")
        
        # Derive or load API credentials
        self._init_api_creds()
        
        logger.info(f"Polymarket client initialized (chain_id={chain_id})")

    @staticmethod
    def _derive_wallet_address(private_key: str) -> str:
        """Derive wallet address from private key.
        
        Args:
            private_key: Hex private key (with or without 0x prefix)
            
        Returns:
            Checksummed wallet address
        """
        from eth_account import Account
        
        # Ensure 0x prefix
        if not private_key.startswith("0x"):
            private_key = "0x" + private_key
        
        account = Account.from_key(private_key)
        return account.address

    def _init_api_creds(self):
        """Initialize or derive API credentials for L2 authentication."""
        from py_clob_client.clob_types import ApiCreds
        
        api_key = os.getenv("CLOB_API_KEY")
        api_secret = os.getenv("CLOB_API_SECRET")
        api_passphrase = os.getenv("CLOB_API_PASSPHRASE")
        
        if api_key and api_secret and api_passphrase:
            # Use provided credentials - must be ApiCreds object, not dict!
            creds = ApiCreds(
                api_key=api_key,
                api_secret=api_secret,
                api_passphrase=api_passphrase,
            )
            self.client.set_api_creds(creds)
            logger.info("Using provided API credentials")
        else:
            # Derive from private key
            try:
                creds = self.client.create_or_derive_api_creds()
                self.client.set_api_creds(creds)
                logger.info("Derived API credentials from private key")
            except Exception as e:
                logger.error(f"Failed to derive API credentials: {e}")
                raise
        
        # Ensure USDC allowance is set for trading
        self._ensure_allowance()
    
    def _ensure_allowance(self):
        """Ensure USDC spending allowance is set for the exchange."""
        from py_clob_client.clob_types import AssetType, BalanceAllowanceParams
        
        try:
            params = BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
            self.client.update_balance_allowance(params)
            logger.info("USDC allowance confirmed")
        except Exception as e:
            logger.warning(f"Failed to update USDC allowance: {e}")

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    @staticmethod
    def usd_to_shares(usd_amount: float, price: float) -> float:
        """Convert USD to shares at given price.
        
        Args:
            usd_amount: Amount in USD
            price: Price per share
            
        Returns:
            Number of shares
            
        Example:
            $100 at $0.75 = 133.33 shares
        """
        if price <= 0:
            raise ValueError(f"Invalid price: {price}")
        return usd_amount / price

    @staticmethod
    def shares_to_usd(shares: float, price: float) -> float:
        """Convert shares to USD at given price.
        
        Args:
            shares: Number of shares
            price: Price per share
            
        Returns:
            Amount in USD
        """
        return shares * price

    # =========================================================================
    # BALANCE & POSITION QUERIES
    # =========================================================================

    async def get_usdc_balance(self) -> float:
        """Get USDC balance from wallet.
        
        Returns:
            USDC balance in dollars
        """
        from py_clob_client.clob_types import AssetType, BalanceAllowanceParams
        
        try:
            # Run sync operation in executor
            loop = asyncio.get_event_loop()
            params = BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
            balance = await loop.run_in_executor(
                None,
                lambda: self.client.get_balance_allowance(params)
            )
            # Balance is returned in USDC units (6 decimals)
            return float(balance.get("balance", 0)) / 1e6
        except Exception as e:
            logger.error(f"Failed to get USDC balance: {e}")
            raise  # Re-raise - USDC balance is critical

    async def get_token_balance(self, token_id: str) -> Optional[float]:
        """Get balance of specific conditional token.

        Args:
            token_id: The clobTokenId (YES or NO token)

        Returns:
            Number of shares held (in human-readable units), or None on API error.

        Note: Callers MUST handle None case - it indicates API failure, not zero balance.

        2026-02-17: Changed to return None on error instead of 0.0 to prevent
        false "position resolved" detection when API is temporarily down.
        """
        from py_clob_client.clob_types import AssetType, BalanceAllowanceParams

        try:
            loop = asyncio.get_event_loop()
            # Query token balance using BalanceAllowanceParams
            params = BalanceAllowanceParams(
                asset_type=AssetType.CONDITIONAL,
                token_id=token_id
            )
            balance = await loop.run_in_executor(
                None,
                lambda: self.client.get_balance_allowance(params)
            )
            # Conditional tokens use 6 decimals (like USDC)
            raw_balance = float(balance.get("balance", 0))
            return raw_balance / 1e6
        except Exception as e:
            logger.warning(f"Failed to get token balance for {token_id}: {e} (returning None)")
            return None

    async def get_positions_by_tokens(self, token_ids: List[str]) -> Dict[str, float]:
        """Get balances for list of token IDs.

        Args:
            token_ids: List of clobTokenIds to check

        Returns:
            Dict of token_id -> balance (shares). Only includes tokens with balance > 0.
            Tokens that returned None (API error) are skipped.

        2026-02-17: Updated to handle None returns from get_token_balance.
        """
        positions = {}
        for token_id in token_ids:
            balance = await self.get_token_balance(token_id)
            # Skip None (API error) and zero/negative balances
            if balance is not None and balance > 0:
                positions[token_id] = balance
        return positions

    # =========================================================================
    # ORDER BOOK QUERIES
    # =========================================================================

    async def get_best_bid_ask(self, token_id: str) -> Tuple[Optional[float], Optional[float]]:
        """Get current best bid and ask for a token.
        
        Args:
            token_id: The clobTokenId
            
        Returns:
            Tuple of (best_bid, best_ask), None if no orders
        """
        try:
            loop = asyncio.get_event_loop()
            book = await loop.run_in_executor(
                None,
                lambda: self.client.get_order_book(token_id)
            )
            
            best_bid = None
            best_ask = None
            
            # OrderBookSummary has .bids and .asks as attributes, not dict keys
            # Each order has .price and .size attributes
            # WARNING: py_clob_client returns UNSORTED orders!
            # Must find best prices manually.
            bids = book.bids or []
            asks = book.asks or []
            
            if bids:
                # Best bid = highest price someone will buy at
                best_bid = max(float(b.price) for b in bids)
            if asks:
                # Best ask = lowest price someone will sell at (what we pay to buy)
                best_ask = min(float(a.price) for a in asks)
                
            return best_bid, best_ask
            
        except Exception as e:
            logger.error(f"Failed to get order book for {token_id}: {e}")
            return None, None

    async def get_midpoint_price(self, token_id: str) -> Optional[float]:
        """Get midpoint price between best bid and ask.
        
        Args:
            token_id: The clobTokenId
            
        Returns:
            Midpoint price, or None if no market
        """
        best_bid, best_ask = await self.get_best_bid_ask(token_id)
        
        if best_bid is not None and best_ask is not None:
            return (best_bid + best_ask) / 2
        elif best_bid is not None:
            return best_bid
        elif best_ask is not None:
            return best_ask
        return None

    # =========================================================================
    # ORDER PLACEMENT
    # =========================================================================

    async def place_limit_order(
        self,
        token_id: str,
        side: str,  # "BUY" or "SELL"
        size_shares: float,
        price: float,
        ttl_seconds: int = 60,
    ) -> OrderResult:
        """Place a limit order.
        
        Args:
            token_id: The clobTokenId for YES or NO token
            side: "BUY" or "SELL"
            size_shares: Number of shares (NOT USD!)
            price: Limit price
            ttl_seconds: Time-to-live for order (default 60s)
            
        Returns:
            OrderResult with success status and details
        """
        try:
            # Convert side string to py-clob-client constant
            order_side = BUY if side.upper() == "BUY" else SELL
            
            # Build order args
            order_args = OrderArgs(
                token_id=token_id,
                price=price,
                size=size_shares,
                side=order_side,
            )
            
            # Create and sign order
            loop = asyncio.get_event_loop()
            signed_order = await loop.run_in_executor(
                None,
                lambda: self.client.create_order(order_args)
            )
            
            # Submit order
            result = await loop.run_in_executor(
                None,
                lambda: self.client.post_order(signed_order, OrderType.GTC)  # Good-til-cancelled
            )
            
            order_id = result.get("orderID") or result.get("order_id")
            
            if order_id:
                logger.info(f"Order placed: {side} {size_shares:.2f} shares @ ${price:.4f} (ID: {order_id})")
                return OrderResult(
                    success=True,
                    order_id=order_id,
                )
            else:
                error = result.get("error", "Unknown error")
                logger.error(f"Order failed: {error}")
                return OrderResult(success=False, error=error)
                
        except Exception as e:
            logger.error(f"Failed to place order: {e}")
            return OrderResult(success=False, error=str(e))

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order.
        
        Args:
            order_id: Order ID to cancel
            
        Returns:
            True if cancelled successfully
        """
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                lambda: self.client.cancel(order_id)
            )
            success = result.get("canceled", False) or result.get("success", False)
            if success:
                logger.info(f"Order cancelled: {order_id}")
            return success
        except Exception as e:
            logger.error(f"Failed to cancel order {order_id}: {e}")
            return False

    async def get_order_status(self, order_id: str) -> Dict:
        """Get status of an order.
        
        Args:
            order_id: Order ID to check
            
        Returns:
            Order details dict
        """
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                lambda: self.client.get_order(order_id)
            )
            return result
        except Exception as e:
            logger.error(f"Failed to get order status {order_id}: {e}")
            return {}

    async def wait_for_fill(
        self,
        order_id: str,
        timeout_seconds: int = 30,
        poll_interval: float = 1.0,
    ) -> OrderResult:
        """Wait for an order to fill.
        
        Args:
            order_id: Order ID to monitor
            timeout_seconds: Max time to wait
            poll_interval: How often to check (seconds)
            
        Returns:
            OrderResult with fill details
        """
        start_time = asyncio.get_event_loop().time()
        
        while True:
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed > timeout_seconds:
                # Timeout - try to cancel
                await self.cancel_order(order_id)
                return OrderResult(
                    success=False,
                    order_id=order_id,
                    error="Order timeout - cancelled"
                )
            
            status = await self.get_order_status(order_id)
            
            if not status:
                await asyncio.sleep(poll_interval)
                continue
            
            order_status = status.get("status", "").upper()
            
            if order_status == "MATCHED" or order_status == "FILLED":
                # Fully filled
                return OrderResult(
                    success=True,
                    order_id=order_id,
                    filled_shares=float(status.get("size_matched", 0)),
                    filled_price=float(status.get("price", 0)),
                )
            elif order_status == "CANCELED" or order_status == "CANCELLED":
                return OrderResult(
                    success=False,
                    order_id=order_id,
                    error="Order cancelled"
                )
            
            await asyncio.sleep(poll_interval)

    # =========================================================================
    # HIGH-LEVEL TRADING METHODS
    # =========================================================================

    async def buy_at_best_ask(
        self,
        token_id: str,
        usd_amount: float,
        max_slippage: float = 0.02,
        timeout_seconds: int = 30,
    ) -> OrderResult:
        """Buy shares at best ask price.
        
        Args:
            token_id: Token to buy
            usd_amount: Amount to spend in USD
            max_slippage: Max acceptable slippage (default 2%)
            timeout_seconds: Order timeout
            
        Returns:
            OrderResult with fill details
        """
        # Get current best ask
        _, best_ask = await self.get_best_bid_ask(token_id)
        
        if best_ask is None:
            return OrderResult(success=False, error="No ask orders in book")
        
        # Calculate shares
        shares = self.usd_to_shares(usd_amount, best_ask)
        
        # Add slippage buffer to price
        limit_price = best_ask * (1 + max_slippage)
        
        # Place order
        result = await self.place_limit_order(
            token_id=token_id,
            side="BUY",
            size_shares=shares,
            price=limit_price,
        )
        
        if not result.success:
            return result
        
        # Wait for fill
        return await self.wait_for_fill(result.order_id, timeout_seconds)

    async def sell_at_best_bid(
        self,
        token_id: str,
        shares: float,
        max_slippage: float = 0.02,
        timeout_seconds: int = 30,
    ) -> OrderResult:
        """Sell shares at best bid price.
        
        Args:
            token_id: Token to sell
            shares: Number of shares to sell
            max_slippage: Max acceptable slippage (default 2%)
            timeout_seconds: Order timeout
            
        Returns:
            OrderResult with fill details
        """
        # Get current best bid
        best_bid, _ = await self.get_best_bid_ask(token_id)
        
        if best_bid is None:
            return OrderResult(success=False, error="No bid orders in book")
        
        # Apply slippage buffer (sell at slightly lower price)
        limit_price = best_bid * (1 - max_slippage)
        
        # Place order
        result = await self.place_limit_order(
            token_id=token_id,
            side="SELL",
            size_shares=shares,
            price=limit_price,
        )
        
        if not result.success:
            return result
        
        # Wait for fill
        return await self.wait_for_fill(result.order_id, timeout_seconds)

    async def sell_fok_market(
        self,
        token_id: str,
        shares: float,
        min_price: float = 0.01,
    ) -> OrderResult:
        """Sell shares immediately with FOK (Fill or Kill) market order.
        
        Used for stop-loss exits - sell immediately at best available price
        or fail entirely. No partial fills, no waiting.
        
        Args:
            token_id: Token to sell
            shares: Number of shares to sell
            min_price: Absolute minimum acceptable price (default $0.01)
            
        Returns:
            OrderResult with fill details
        """
        try:
            order_side = SELL
            
            # Build order at minimum price - this is effectively a market sell
            # FOK will fill at best available price or reject entirely
            order_args = OrderArgs(
                token_id=token_id,
                price=min_price,
                size=shares,
                side=order_side,
            )
            
            loop = asyncio.get_event_loop()
            signed_order = await loop.run_in_executor(
                None,
                lambda: self.client.create_order(order_args)
            )
            
            # Submit as FOK - must fill immediately and completely or cancel
            result = await loop.run_in_executor(
                None,
                lambda: self.client.post_order(signed_order, OrderType.FOK)
            )
            
            order_id = result.get("orderID") or result.get("order_id")
            status = result.get("status", "").upper()
            
            # FOK orders fill immediately or are rejected
            if status == "MATCHED" or status == "FILLED":
                filled_shares = float(result.get("size_matched", shares))
                filled_price = float(result.get("price", min_price))
                logger.info(
                    f"FOK SELL filled: {filled_shares:.2f} shares @ ${filled_price:.4f}"
                )
                return OrderResult(
                    success=True,
                    order_id=order_id,
                    filled_shares=filled_shares,
                    filled_price=filled_price,
                )
            elif order_id:
                # Order placed but need to check status
                status = await self.get_order_status(order_id)
                order_state = status.get("status", "").upper()
                
                if order_state in ("MATCHED", "FILLED"):
                    return OrderResult(
                        success=True,
                        order_id=order_id,
                        filled_shares=float(status.get("size_matched", shares)),
                        filled_price=float(status.get("price", min_price)),
                    )
                else:
                    # FOK rejected
                    return OrderResult(
                        success=False,
                        order_id=order_id,
                        error=f"FOK order rejected (status: {order_state})"
                    )
            else:
                error = result.get("error", "FOK order rejected - no fill available")
                logger.warning(f"FOK SELL rejected: {error}")
                return OrderResult(success=False, error=error)
                
        except Exception as e:
            logger.error(f"FOK sell failed: {e}")
            return OrderResult(success=False, error=str(e))

    # =========================================================================
    # DATA API METHODS (2026-02-18)
    # =========================================================================

    async def get_positions_from_data_api(self) -> List[Dict]:
        """Fetch all positions from Polymarket Data API.
        
        This is the authoritative source for current positions.
        Returns ALL positions with non-zero balance, including:
        - size: number of shares
        - avgPrice: average entry price
        - currentValue: current market value
        - asset: token_id
        - title: market title
        - outcome: YES/NO
        - curPrice: current price
        
        2026-02-18: Added to fix position tracking issues.
        """
        import aiohttp
        
        # Get funder address (the wallet holding positions)
        funder = os.getenv("POLY_FUNDER_ADDRESS")
        if not funder:
            funder = self._derive_wallet_address(self.private_key)
        
        url = "https://data-api.polymarket.com/positions"
        params = {"user": funder}
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, timeout=30) as resp:
                    if resp.status != 200:
                        logger.error(f"Data API error: {resp.status}")
                        return []
                    
                    data = await resp.json()
                    
                    # Filter to non-zero positions
                    positions = [p for p in data if p.get("size", 0) > 0]
                    
                    logger.info(f"Data API returned {len(positions)} active positions")
                    return positions
                    
        except Exception as e:
            logger.error(f"Failed to fetch positions from Data API: {e}")
            return []

    async def get_position_by_token(self, token_id: str) -> Optional[Dict]:
        """Get position for a specific token from Data API.
        
        Args:
            token_id: The clobTokenId (asset)
            
        Returns:
            Position dict or None if not found
        """
        positions = await self.get_positions_from_data_api()
        
        for p in positions:
            if p.get("asset") == token_id:
                return p
        
        return None
