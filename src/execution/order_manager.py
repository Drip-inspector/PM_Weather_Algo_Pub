"""Order management and spending ledger for live trading.

Handles order lifecycle, retries, and exposure tracking.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional

from loguru import logger

from .polymarket_client import PolymarketClient, OrderResult


@dataclass
class PendingOrder:
    """Tracks a pending order."""
    order_id: str
    token_id: str
    side: str
    size_shares: float
    price: float
    usd_amount: float
    created_at: datetime = field(default_factory=datetime.utcnow)
    retries: int = 0


class SpendingLedger:
    """In-memory exposure tracker - deducted BEFORE order placed.
    
    Prevents double-spending if DB write fails after order fills.
    """

    def __init__(self, max_exposure: float):
        """Initialize spending ledger.
        
        Args:
            max_exposure: Maximum allowed exposure in USD
        """
        self.max_exposure = max_exposure
        self.committed_exposure = 0.0  # Orders placed, not yet confirmed
        self.confirmed_exposure = 0.0  # Orders filled, in DB
        self._lock = asyncio.Lock()
        
        logger.info(f"SpendingLedger initialized: max_exposure=${max_exposure}")

    async def reserve(self, amount: float) -> bool:
        """Reserve exposure before placing order.
        
        Args:
            amount: USD amount to reserve
            
        Returns:
            False if would exceed limit
        """
        async with self._lock:
            total = self.committed_exposure + self.confirmed_exposure + amount
            if total > self.max_exposure:
                logger.warning(
                    f"Exposure limit would be exceeded: "
                    f"${total:.2f} > ${self.max_exposure:.2f}"
                )
                return False
            self.committed_exposure += amount
            logger.debug(f"Reserved ${amount:.2f} exposure (committed: ${self.committed_exposure:.2f})")
            return True

    async def confirm(self, amount: float):
        """Move from committed to confirmed after fill + DB write.
        
        Args:
            amount: USD amount to confirm
        """
        async with self._lock:
            self.committed_exposure = max(0, self.committed_exposure - amount)
            self.confirmed_exposure += amount
            logger.debug(
                f"Confirmed ${amount:.2f} exposure "
                f"(committed: ${self.committed_exposure:.2f}, "
                f"confirmed: ${self.confirmed_exposure:.2f})"
            )

    async def release(self, amount: float):
        """Release reservation if order fails.
        
        Args:
            amount: USD amount to release
        """
        async with self._lock:
            self.committed_exposure = max(0, self.committed_exposure - amount)
            logger.debug(f"Released ${amount:.2f} exposure (committed: ${self.committed_exposure:.2f})")

    async def close_position(self, amount: float):
        """Remove exposure when position is closed.
        
        Args:
            amount: USD amount to remove from confirmed
        """
        async with self._lock:
            self.confirmed_exposure = max(0, self.confirmed_exposure - amount)
            logger.debug(f"Closed ${amount:.2f} exposure (confirmed: ${self.confirmed_exposure:.2f})")

    async def sync_from_db(self, db_exposure: float):
        """Sync confirmed exposure from DB (on startup/hourly).
        
        Args:
            db_exposure: Current exposure from database
        """
        async with self._lock:
            old_confirmed = self.confirmed_exposure
            self.confirmed_exposure = db_exposure
            logger.info(
                f"Synced exposure from DB: ${old_confirmed:.2f} -> ${db_exposure:.2f}"
            )

    @property
    def total_exposure(self) -> float:
        """Get total exposure (committed + confirmed)."""
        return self.committed_exposure + self.confirmed_exposure

    @property
    def available_exposure(self) -> float:
        """Get available exposure."""
        return max(0, self.max_exposure - self.total_exposure)


class OrderManager:
    """Manages order placement, tracking, and retries."""

    def __init__(
        self,
        client: PolymarketClient,
        ledger: SpendingLedger,
        max_retries: int = 2,
        retry_delay: float = 5.0,
    ):
        """Initialize order manager.
        
        Args:
            client: Polymarket CLOB client
            ledger: Spending ledger for exposure tracking
            max_retries: Max retry attempts for failed orders
            retry_delay: Seconds between retries
        """
        self.client = client
        self.ledger = ledger
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        
        self.pending_orders: Dict[str, PendingOrder] = {}
        self.consecutive_failures = 0
        self.circuit_breaker_tripped = False
        # 2026-02-17: Track when circuit breaker was tripped for auto-reset
        self._circuit_breaker_time: Optional[datetime] = None
        self._circuit_breaker_auto_reset_hours = 1  # Auto-reset after 1 hour

        # Rate limiting per market
        self.last_trade_time: Dict[str, datetime] = {}
        self.min_trade_interval = 2.0  # seconds per market (was 10s, now 2s)

    def _check_rate_limit(self, market_id: str) -> bool:
        """Check if we can trade this market (rate limiting).
        
        Args:
            market_id: Market identifier
            
        Returns:
            True if trade is allowed
        """
        if market_id not in self.last_trade_time:
            return True
        
        elapsed = (datetime.utcnow() - self.last_trade_time[market_id]).total_seconds()
        return elapsed >= self.min_trade_interval

    def _record_trade(self, market_id: str):
        """Record trade time for rate limiting."""
        self.last_trade_time[market_id] = datetime.utcnow()

    async def submit_buy_order(
        self,
        token_id: str,
        market_id: str,
        usd_amount: float,
        max_slippage: float = 0.02,
        timeout_seconds: int = 30,
    ) -> OrderResult:
        """Submit a buy order - SINGLE ATTEMPT ONLY.
        
        2026-02-18: REMOVED RETRY LOOP - retries caused duplicate purchases
        when API returned error but order actually succeeded on-chain.
        
        Retries are ONLY for sell/stop-loss orders where we must exit.
        
        Args:
            token_id: Token to buy
            market_id: Market identifier (for rate limiting)
            usd_amount: USD amount to spend
            max_slippage: Max acceptable slippage
            timeout_seconds: Order timeout
            
        Returns:
            OrderResult with fill details
        """
        # Check circuit breaker with auto-reset after 1 hour
        if self.circuit_breaker_tripped:
            if self._circuit_breaker_time:
                elapsed_hours = (datetime.utcnow() - self._circuit_breaker_time).total_seconds() / 3600
                if elapsed_hours >= self._circuit_breaker_auto_reset_hours:
                    logger.info(f"Circuit breaker auto-reset after {elapsed_hours:.1f} hours")
                    self.reset_circuit_breaker()
                else:
                    logger.error(f"Circuit breaker tripped - paused ({elapsed_hours:.1f}h / {self._circuit_breaker_auto_reset_hours}h)")
                    return OrderResult(success=False, error="Circuit breaker tripped")
            else:
                logger.error("Circuit breaker tripped - live trading paused")
                return OrderResult(success=False, error="Circuit breaker tripped")

        # Check rate limit - if limited, fail immediately (don't wait)
        if not self._check_rate_limit(market_id):
            logger.warning(f"Rate limited on market {market_id}, skipping order")
            return OrderResult(success=False, error="Rate limited - try again later")

        # Reserve exposure BEFORE placing order
        if not await self.ledger.reserve(usd_amount):
            return OrderResult(success=False, error="Exposure limit reached")
        
        # SINGLE ATTEMPT - no retries for buy orders
        try:
            result = await self.client.buy_at_best_ask(
                token_id=token_id,
                usd_amount=usd_amount,
                max_slippage=max_slippage,
                timeout_seconds=timeout_seconds,
            )
            
            if result.success:
                # Success - confirm exposure, reset failure count
                await self.ledger.confirm(usd_amount)
                self.consecutive_failures = 0
                self._record_trade(market_id)
                return result
            else:
                # Order failed - release reservation
                await self.ledger.release(usd_amount)
                self.consecutive_failures += 1
                logger.warning(f"Buy order failed: {result.error}")
                
                # Check circuit breaker (3 consecutive failures)
                if self.consecutive_failures >= 3:
                    self.circuit_breaker_tripped = True
                    self._circuit_breaker_time = datetime.utcnow()
                    logger.critical(
                        f"CIRCUIT BREAKER TRIPPED - 3 consecutive failures. "
                        f"Live trading paused. Auto-reset in {self._circuit_breaker_auto_reset_hours}h."
                    )
                
                return result
                
        except Exception as e:
            # Exception - release reservation
            await self.ledger.release(usd_amount)
            self.consecutive_failures += 1
            logger.error(f"Buy order exception: {e}")
            
            # Check circuit breaker
            if self.consecutive_failures >= 3:
                self.circuit_breaker_tripped = True
                self._circuit_breaker_time = datetime.utcnow()
                logger.critical(
                    f"CIRCUIT BREAKER TRIPPED - 3 consecutive failures. "
                    f"Live trading paused. Auto-reset in {self._circuit_breaker_auto_reset_hours}h."
                )
            
            return OrderResult(success=False, error=str(e))

    async def submit_sell_order(
        self,
        token_id: str,
        market_id: str,
        shares: float,
        position_cost: float,  # Original USD cost for ledger
        max_slippage: float = 0.02,
        timeout_seconds: int = 30,
        is_stop_loss: bool = False,
    ) -> OrderResult:
        """Submit a sell order (for stop-loss or exit).
        
        For stop-loss: Uses aggressive retry with price degradation.
        - Attempt 1: Best bid (normal)
        - Attempt 2: 5% worse price (after 30s timeout)
        - Attempt 3: 10% worse price (panic sell)
        
        Args:
            token_id: Token to sell
            market_id: Market identifier
            shares: Number of shares to sell
            position_cost: Original position cost in USD (for ledger)
            max_slippage: Max acceptable slippage
            timeout_seconds: Order timeout per attempt
            is_stop_loss: If True, use aggressive retry with price degradation
            
        Returns:
            OrderResult with fill details
        """
        # Check circuit breaker with auto-reset after 1 hour
        # 2026-02-17: Added time-based auto-reset
        if self.circuit_breaker_tripped:
            if self._circuit_breaker_time:
                elapsed_hours = (datetime.utcnow() - self._circuit_breaker_time).total_seconds() / 3600
                if elapsed_hours >= self._circuit_breaker_auto_reset_hours:
                    logger.info(f"Circuit breaker auto-reset after {elapsed_hours:.1f} hours")
                    self.reset_circuit_breaker()
                else:
                    logger.error(f"Circuit breaker tripped - paused ({elapsed_hours:.1f}h / {self._circuit_breaker_auto_reset_hours}h)")
                    return OrderResult(success=False, error="Circuit breaker tripped")
            else:
                logger.error("Circuit breaker tripped - live trading paused")
                return OrderResult(success=False, error="Circuit breaker tripped")

        # Stop-loss uses aggressive retry with price degradation
        if is_stop_loss:
            return await self._submit_stop_loss_sell(
                token_id, market_id, shares, position_cost, timeout_seconds
            )
        
        # Normal sell - standard retry
        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                result = await self.client.sell_at_best_bid(
                    token_id=token_id,
                    shares=shares,
                    max_slippage=max_slippage,
                    timeout_seconds=timeout_seconds,
                )
                
                if result.success:
                    # Success - release exposure from ledger
                    await self.ledger.close_position(position_cost)
                    self.consecutive_failures = 0
                    self._record_trade(market_id)
                    return result
                else:
                    last_error = result.error
                    logger.warning(f"Sell attempt {attempt + 1} failed: {last_error}")
                    
            except Exception as e:
                last_error = str(e)
                logger.error(f"Sell attempt {attempt + 1} exception: {e}")
            
            # Wait before retry
            if attempt < self.max_retries:
                await asyncio.sleep(self.retry_delay)
        
        # All retries failed
        self.consecutive_failures += 1

        # Check circuit breaker
        if self.consecutive_failures >= 3:
            self.circuit_breaker_tripped = True
            self._circuit_breaker_time = datetime.utcnow()  # 2026-02-17: Track for auto-reset
            logger.critical(
                f"🚨 CIRCUIT BREAKER TRIPPED - 3 consecutive failures. "
                f"Live trading paused. Auto-reset in {self._circuit_breaker_auto_reset_hours}h."
            )

        return OrderResult(success=False, error=f"Sell failed after {self.max_retries + 1} attempts: {last_error}")

    async def _submit_stop_loss_sell(
        self,
        token_id: str,
        market_id: str,
        shares: float,
        position_cost: float,
        timeout_seconds: int = 30,
    ) -> OrderResult:
        """Stop-loss sell using FOK market order with retry logic.
        
        Flow per Drip spec (2026-02-16):
        1. Place market order at current best bid
        2. Check every 5s if filled (3 checks = 15s total)
        3. If not filled, retry the order
        4. Max 3 order attempts total
        5. If all fail, alert for manual intervention
        """
        MAX_ORDER_ATTEMPTS = 3
        FILL_CHECK_INTERVAL = 5  # seconds
        FILL_CHECK_COUNT = 3     # checks per attempt
        
        last_error = None
        
        for attempt in range(1, MAX_ORDER_ATTEMPTS + 1):
            logger.warning(
                f"🛑 STOP-LOSS FOK attempt {attempt}/{MAX_ORDER_ATTEMPTS}: "
                f"{shares:.2f} shares (token: {token_id[:16]}...)"
            )
            
            try:
                # Place FOK market order at current best bid
                result = await self.client.sell_fok_market(
                    token_id=token_id,
                    shares=shares,
                    min_price=0.01,  # Accept any price - we need out
                )
                
                if result.success:
                    # Filled immediately
                    await self.ledger.close_position(position_cost)
                    self.consecutive_failures = 0
                    self._record_trade(market_id)
                    
                    logger.info(
                        f"✅ Stop-loss filled on attempt {attempt}: "
                        f"{result.filled_shares:.2f} shares @ ${result.filled_price:.4f}"
                    )
                    return result
                
                # FOK rejected - check 3 times with 5s delays to confirm
                # (FOK should reject immediately, but this handles edge cases)
                for check in range(1, FILL_CHECK_COUNT + 1):
                    logger.debug(f"Fill check {check}/{FILL_CHECK_COUNT} after 5s...")
                    await asyncio.sleep(FILL_CHECK_INTERVAL)

                    # Check if we still hold the tokens
                    # 2026-02-17: Handle None return (API error) - don't assume closed
                    remaining = await self.client.get_token_balance(token_id)
                    if remaining is None:
                        logger.warning(f"Could not verify balance on check {check} - API error")
                        continue  # Try next check
                    if remaining < 0.01:  # Position closed
                        logger.info(f"✅ Stop-loss confirmed filled on check {check}")
                        await self.ledger.close_position(position_cost)
                        self.consecutive_failures = 0
                        self._record_trade(market_id)
                        return OrderResult(
                            success=True,
                            filled_shares=shares,
                            filled_price=0.0,  # Unknown exact price
                        )
                
                last_error = result.error or "FOK not filled after 3 checks"
                logger.warning(f"Stop-loss attempt {attempt} not filled: {last_error}")
                
            except Exception as e:
                last_error = str(e)
                logger.error(f"Stop-loss attempt {attempt} exception: {e}")
            
            # Brief pause before next order attempt
            if attempt < MAX_ORDER_ATTEMPTS:
                await asyncio.sleep(2)
        
        # All attempts failed - CRITICAL: needs human intervention
        self.consecutive_failures += 1
        
        logger.critical(
            f"🚨 STOP-LOSS FAILED after {MAX_ORDER_ATTEMPTS} attempts! "
            f"Token: {token_id}, Shares: {shares:.2f}, Error: {last_error}\n"
            f"HUMAN INTERVENTION REQUIRED - Position may be stuck!"
        )
        
        # Don't trip circuit breaker for stop-loss failures - we want other exits to still work
        
        return OrderResult(
            success=False, 
            error=f"STOP-LOSS FAILED after {MAX_ORDER_ATTEMPTS} attempts: {last_error}. Manual intervention required."
        )

    def reset_circuit_breaker(self):
        """Manually reset the circuit breaker.

        2026-02-17: Also clears timestamp for auto-reset tracking.
        """
        self.circuit_breaker_tripped = False
        self.consecutive_failures = 0
        self._circuit_breaker_time = None
        logger.info("Circuit breaker reset - live trading resumed")
