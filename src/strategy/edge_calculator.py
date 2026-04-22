"""Edge calculator with critical unit conversion and rounding bug fixes.

Bug Fix #1: All probability calculations are done in Celsius.
Brackets are converted to Celsius before calculating probabilities.

Bug Fix #2: Account for Polymarket's temperature rounding.
Polymarket uses Wunderground as resolution source, which displays temps in whole °F.
For C markets, there's a double rounding chain: actual → round(F) → convert to C → round(C).
This affects effective bracket thresholds!

2026-02-13: Added rounding-aware probability calculations to avoid Seoul-type losses.
2026-02-16: Added city-specific edge thresholds based on MAE + spread.
"""

from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
from loguru import logger
from scipy import stats

from ..core.models import Bracket, BracketType, Forecast, Market, Signal
from ..calibration.loader import get_city_uncertainty, get_city_bias, calculate_lead_days
from ..utils.rounding import (
    get_effective_threshold_c,
    get_effective_threshold_f,
    get_effective_range_c,
    get_effective_range_f,
)




def get_min_edge_for_city(city: str, bracket: Optional[Bracket] = None,
                          target_date: datetime = None, lead_days: int = 1) -> float:
    """Calculate minimum edge threshold using actual spread + MAE penalty.

    Formula: min_edge = actual_spread + MAE_penalty

    Where:
    - actual_spread: From CLOB order book (yes_ask + no_ask - 1.0), floor 2%
    - MAE_penalty: 0.5% per 0.1°C MAE above 0.3°C baseline (5% per 1°C excess)
    - MAE is derived from seasonal sigma: MAE ≈ 0.949σ for Student's t with df=5

    This ensures:
    - Tight-spread markets need less edge
    - Wide-spread markets need more edge
    - Less accurate cities/seasons need more edge

    Args:
        city: City name
        bracket: Optional bracket for actual spread calculation
        target_date: Target date for seasonal sigma lookup
        lead_days: Lead time in days for sigma lookup

    Returns:
        Minimum edge threshold for this city/bracket
    """
    # Derive MAE from seasonal sigma (MAE ≈ 0.949σ for Student's t with df=5)
    sigma = get_city_uncertainty(city, lead_days=lead_days, target_date=target_date, default=1.5)
    mae = sigma * 0.949
    
    # MAE penalty: 0.5% per 0.1°C above 0.3 baseline
    # London (0.39°C): penalty = (0.39-0.3) * 0.05 = 0.45%
    # Seoul (0.92°C): penalty = (0.92-0.3) * 0.05 = 3.1%
    excess_mae = max(0, mae - 0.3)
    mae_penalty = excess_mae * 0.05  # 5% per 1°C excess
    
    # Get actual spread from bracket if available
    if bracket and bracket.yes_ask and bracket.no_ask:
        # Spread = (yes_ask + no_ask) - 1.0
        # E.g., yes_ask=0.52, no_ask=0.55 → spread = 0.07 (7%)
        actual_spread = (bracket.yes_ask + bracket.no_ask) - 1.0
        actual_spread = max(0.02, actual_spread)  # Floor at 2%
    else:
        actual_spread = 0.05  # Default 5% if no CLOB data
    
    min_edge = actual_spread + mae_penalty
    
    logger.debug(f"City {city}: spread={actual_spread:.1%} + MAE_penalty={mae_penalty:.1%} = min_edge={min_edge:.1%}")
    
    return min_edge


def normalize_market_prices(brackets: List[Bracket]) -> Dict[str, float]:
    """Normalize market prices to sum to 1.0 for probability analysis.

    Uses CLOB yes_ask prices (actual order book) not stale API prices.
    YES prices across brackets form an implied probability distribution.

    Args:
        brackets: List of brackets with CLOB prices

    Returns:
        Dict of bracket_id -> normalized price
    """
    # Sum all YES ask prices from CLOB (or fall back to API if no CLOB)
    total = 0.0
    for b in brackets:
        price = b.yes_ask if b.yes_ask else b.current_price
        if price is not None:
            total += price

    if total == 0:
        logger.warning("Total market price is 0, cannot normalize")
        return {}

    # Normalize
    normalized = {}
    for bracket in brackets:
        price = bracket.yes_ask if bracket.yes_ask else bracket.current_price
        if price is not None and bracket.bracket_id:
            normalized[bracket.bracket_id] = price / total

    return normalized


def get_effective_bounds_celsius(bracket: Bracket) -> Tuple[float, float]:
    """
    Get EFFECTIVE bracket bounds in Celsius, accounting for PM rounding.
    
    CRITICAL: Polymarket rounds temperatures before comparing to brackets.
    - F markets: Wunderground rounds to whole °F
    - C markets: Wunderground rounds to whole °F, then converts to C, then rounds to whole °C
    
    This widens the effective range of each bracket!
    
    Example: ">=9°C" bracket
    - Naive threshold: 9.0°C
    - Effective threshold: 8.611°C (because 8.611°C → 47.5°F → 48°F → 8.89°C → 9°C)
    
    Args:
        bracket: Temperature bracket
        
    Returns:
        Tuple of (effective_min_c, effective_max_c) in Celsius
    """
    # First get the nominal bounds in Celsius
    min_c, max_c = bracket.to_celsius()
    
    # Now adjust for rounding based on bracket type and unit
    if bracket.temp_unit == 'F':
        # Fahrenheit markets: simple ±0.5°F rounding
        if bracket.bracket_type == BracketType.LOWER_UNBOUNDED:
            # "<= X°F" or "X°F or below"
            # Effective max: anything that rounds to X or below
            eff_max_f = get_effective_threshold_f(bracket.max_temp, 'lte')
            effective_max_c = (eff_max_f - 32) * 5 / 9
            effective_min_c = float('-inf')
            
        elif bracket.bracket_type == BracketType.UPPER_UNBOUNDED:
            # ">= X°F" or "X°F or higher"  
            # Effective min: anything that rounds to X or above
            eff_min_f = get_effective_threshold_f(bracket.min_temp, 'gte')
            effective_min_c = (eff_min_f - 32) * 5 / 9
            effective_max_c = float('inf')
            
        elif bracket.bracket_type in (BracketType.RANGE, BracketType.SINGLE_DEGREE):
            # Range like "42-43°F" or single "42°F"
            eff_min_f, eff_max_f = get_effective_range_f(bracket.min_temp, bracket.max_temp)
            effective_min_c = (eff_min_f - 32) * 5 / 9
            effective_max_c = (eff_max_f - 32) * 5 / 9
        else:
            # Unknown type, fall back to naive
            effective_min_c, effective_max_c = min_c, max_c
            
    else:  # Celsius markets
        # Celsius markets: double rounding (F round → C convert → C round)
        if bracket.bracket_type == BracketType.LOWER_UNBOUNDED:
            # "<= X°C" or "X°C or below"
            effective_max_c = get_effective_threshold_c(bracket.max_temp, 'lte')
            effective_min_c = float('-inf')
            
        elif bracket.bracket_type == BracketType.UPPER_UNBOUNDED:
            # ">= X°C" or "X°C or higher"
            effective_min_c = get_effective_threshold_c(bracket.min_temp, 'gte')
            effective_max_c = float('inf')
            
        elif bracket.bracket_type in (BracketType.RANGE, BracketType.SINGLE_DEGREE):
            # Range like "8-9°C" or single "8°C"
            effective_min_c, effective_max_c = get_effective_range_c(bracket.min_temp, bracket.max_temp)
        else:
            # Unknown type, fall back to naive
            effective_min_c, effective_max_c = min_c, max_c
    
    # Log the adjustment
    if min_c != float('-inf') and effective_min_c != float('-inf'):
        min_delta = effective_min_c - min_c
    else:
        min_delta = 0
    if max_c != float('inf') and effective_max_c != float('inf'):
        max_delta = effective_max_c - max_c
    else:
        max_delta = 0
        
    if abs(min_delta) > 0.01 or abs(max_delta) > 0.01:
        logger.debug(f"Rounding adjustment for '{bracket.title}': "
                    f"[{min_c:.2f}, {max_c:.2f}] -> [{effective_min_c:.2f}, {effective_max_c:.2f}]°C "
                    f"(delta: {min_delta:+.3f}, {max_delta:+.3f})")
    
    return effective_min_c, effective_max_c


def calculate_bracket_probability(forecast: Forecast, bracket: Bracket, city: Optional[str] = None) -> float:
    """Calculate probability that temperature falls in bracket.

    Bug Fix #1: CRITICAL - Convert bracket to Celsius before calculation.
    Bug Fix #2: CRITICAL - Use EFFECTIVE thresholds accounting for PM rounding.

    All probability math is done in Celsius.
    Uses Student's t-distribution with df=5 for fat tails.

    Args:
        forecast: Weather forecast (always in Celsius)
        bracket: Temperature bracket (may be in Fahrenheit)
        city: Optional city name for calibrated sigma override

    Returns:
        Probability (0 to 1)
    """
    # CRITICAL: Get effective bounds accounting for PM rounding rules
    min_c, max_c = get_effective_bounds_celsius(bracket)

    # Use forecast temperature and uncertainty (already in Celsius)
    mu = forecast.high_temp_c
    sigma = forecast.uncertainty_c  # start with ensemble

    # Calculate lead days for lead-time-specific calibration (24h vs 48h)
    target_dt = getattr(forecast, 'target_date', None)
    lead_days = calculate_lead_days(target_dt) if target_dt else 1

    # Apply bias correction: shift forecast mean to account for systematic error
    # Bias convention: actual - forecast (positive = forecast under-predicts)
    # Correction: add bias to forecast to center distribution on expected actual
    if city:
        bias = get_city_bias(city, lead_days=lead_days, default=0.0,
                             target_date=target_dt)
        if bias != 0.0:
            mu += bias
            logger.debug(f"Bias correction for {city}: {forecast.high_temp_c:.1f} + {bias:+.2f} = {mu:.1f}°C (lead={lead_days}d)")

    # Override with calibrated seasonal sigma if city known
    if city:
        calibrated = get_city_uncertainty(
            city,
            lead_days=lead_days,
            target_date=target_dt,
            default=0.0
        )
        if calibrated > 0:
            sigma = calibrated

    if sigma <= 0:
        logger.warning(f"Invalid uncertainty: {sigma}, using default 2.0°C")
        sigma = 2.0

    # Use Student's t-distribution with df=5 for fat tails
    df = 5
    dist = stats.t(df=df, loc=mu, scale=sigma)

    # Calculate probability
    if min_c == float('-inf'):
        # Lower unbounded: P(T <= max)
        prob = dist.cdf(max_c)
    elif max_c == float('inf'):
        # Upper unbounded: P(T >= min)
        prob = 1 - dist.cdf(min_c)
    else:
        # Range: P(min <= T <= max)
        prob = dist.cdf(max_c) - dist.cdf(min_c)

    # Clamp to [0, 1]
    prob = max(0.0, min(1.0, prob))

    logger.debug(f"Bracket '{bracket.title}' effective [{min_c:.2f}, {max_c:.2f}]°C: "
                 f"P={prob:.3f} (forecast: {mu:.1f}±{sigma:.1f}°C)")

    return prob


def calculate_effective_edge(raw_edge: float, execution_cost: float = 0.03) -> float:
    """Calculate effective edge after execution cost.
    
    DEPRECATED: This function is no longer used. Edge calculation now uses
    spread-based thresholds (actual_spread + MAE_penalty) instead of a
    fixed execution cost. Kept for backward compatibility.

    Args:
        raw_edge: Raw edge (forecast_prob - market_price)
        execution_cost: Execution cost as decimal (default 3%)

    Returns:
        Effective edge
    """
    return raw_edge - execution_cost


def calculate_spread_cost(bracket, direction: str) -> float:
    """Calculate the actual spread cost for a trade using real CLOB prices.
    
    The spread cost is: actual_price_paid - theoretical_fair_value
    
    For BUY_NO:
        - Theoretical NO value = 1 - normalized_yes_price (from probability analysis)
        - Actual NO cost = bracket.no_ask (from order book)
        - Spread cost = no_ask - (1 - normalized_yes_price)
    
    For BUY_YES:
        - Theoretical YES value = normalized_yes_price
        - Actual YES cost = bracket.yes_ask
        - Spread cost = yes_ask - normalized_yes_price
    
    Args:
        bracket: Bracket with CLOB prices
        direction: 'BUY_YES' or 'BUY_NO'
        
    Returns:
        Spread cost (usually positive, meaning execution costs money)
    """
    # Use current_price as the "fair" price (normalized from market)
    # This is what probability analysis says the bracket should be worth
    fair_yes = bracket.current_price or 0.5
    
    if direction == 'BUY_NO':
        theoretical_no = 1 - fair_yes
        actual_no = bracket.no_ask if bracket.no_ask else theoretical_no
        return actual_no - theoretical_no
    else:  # BUY_YES
        actual_yes = bracket.yes_ask if bracket.yes_ask else fair_yes
        return actual_yes - fair_yes


def apply_convergence_filter(brackets: List[Bracket], threshold: float = 0.92) -> bool:
    """Check if market should be skipped due to convergence filter.

    Skip market if any bracket YES price > threshold (market too certain).

    Args:
        brackets: List of brackets
        threshold: Convergence threshold (default 92%)

    Returns:
        True if market should be skipped
    """
    for bracket in brackets:
        # Use CLOB yes_ask price, not stale API price
        yes_price = bracket.yes_ask if bracket.yes_ask else bracket.current_price
        if yes_price is not None and yes_price > threshold:
            logger.info(f"Market filtered by convergence: bracket '{bracket.title}' "
                       f"price {yes_price:.2f} > {threshold:.2f}")
            return True
    return False


def calculate_market_edge(forecast: Forecast, market: Market, 
                          min_edge: float = 0.07,
                          convergence_threshold: float = 0.92,
                          city: str = None) -> List[Signal]:
    """Calculate trading edge for all brackets in a market.

    Main entry point for edge calculation.
    
    2026-02-16: Added city-specific edge thresholds based on spread + MAE.

    Args:
        forecast: Weather forecast
        market: Polymarket market
        min_edge: Fallback minimum edge if city not provided (default 7%)
        convergence_threshold: Convergence filter threshold (default 92%)
        city: City name for city-specific edge threshold

    Returns:
        List of Signal objects with positive effective edge
    """
    # Apply convergence filter
    if apply_convergence_filter(market.brackets, convergence_threshold):
        return []

    # Normalize market prices
    normalized_prices = normalize_market_prices(market.brackets)

    if not normalized_prices:
        logger.warning(f"Could not normalize prices for market {market.market_id}")
        return []

    signals = []

    for bracket in market.brackets:
        if bracket.bracket_id not in normalized_prices:
            continue

        # ONLY use CLOB prices - skip brackets without them
        # Never fall back to stale API prices
        if not bracket.yes_ask or not bracket.no_ask:
            logger.debug(f"Skipping {bracket.title[:40]} - no CLOB prices")
            continue

        # Get city-specific and bracket-specific minimum edge
        if city:
            target_dt = getattr(forecast, 'target_date', None)
            lead_days = calculate_lead_days(target_dt) if target_dt else 1
            bracket_min_edge = get_min_edge_for_city(city, bracket,
                                                      target_date=target_dt,
                                                      lead_days=lead_days)
        else:
            bracket_min_edge = min_edge

        # Calculate forecast probability
        forecast_prob = calculate_bracket_probability(forecast, bracket, city=city)

        # Compute sigma used for logging (same logic as calculate_bracket_probability)
        _sigma = forecast.uncertainty_c
        if city:
            _cal = get_city_uncertainty(city, target_date=getattr(forecast, 'target_date', None), default=0.0)
            if _cal > 0:
                _sigma = _cal
        if _sigma <= 0:
            _sigma = 2.0

        # Use ACTUAL CLOB prices (independent order books!)
        yes_price = bracket.yes_ask  # What we pay to BUY YES
        no_price = bracket.no_ask    # What we pay to BUY NO (NOT 1 - yes_price!)
        
        # Calculate raw edges (no separate execution_cost - it's in the spread)
        raw_edge_yes = forecast_prob - yes_price
        raw_edge_no = (1 - forecast_prob) - no_price

        # Effective edge = raw edge (spread already accounted for in min_edge)
        effective_edge_yes = raw_edge_yes
        effective_edge_no = raw_edge_no
        
        # Use yes_price for signal's market_price (for BUY_YES signals)
        # This ensures the signal reflects actual execution price
        market_price = yes_price

        # Create signals for opportunities with effective edge >= bracket_min_edge
        if effective_edge_yes >= bracket_min_edge:
            signal = Signal(
                market_id=market.market_id,
                bracket_id=bracket.bracket_id,
                bracket_title=bracket.title,
                direction="BUY_YES",
                forecast_prob=forecast_prob,
                market_price=market_price,
                raw_edge=raw_edge_yes,
                effective_edge=effective_edge_yes,
                forecast=forecast,
                timestamp=datetime.utcnow(),
                yes_token_id=bracket.yes_token_id,
                no_token_id=bracket.no_token_id,
                sigma_used=_sigma,
            )
            signals.append(signal)

        # Standard edge threshold for most positions
        if effective_edge_no >= bracket_min_edge:
            signal = Signal(
                market_id=market.market_id,
                bracket_id=bracket.bracket_id,
                bracket_title=bracket.title,
                direction="BUY_NO",
                forecast_prob=forecast_prob,
                market_price=no_price,  # Use NO ask price (what we actually pay)
                raw_edge=raw_edge_no,
                effective_edge=effective_edge_no,
                forecast=forecast,
                timestamp=datetime.utcnow(),
                yes_token_id=bracket.yes_token_id,
                no_token_id=bracket.no_token_id,
                sigma_used=_sigma,
            )
            signals.append(signal)
        # Confident NO: lower threshold for cheap YES brackets (≤10¢)
        # ONLY applies if standard threshold NOT met (elif prevents duplicates)
        # Use 50% of bracket_min_edge, but never below 3% floor
        # (Below 3%, execution costs eat most of the edge)
        elif yes_price <= 0.10:
            confident_no_threshold = max(0.03, bracket_min_edge * 0.5)
            if effective_edge_no >= confident_no_threshold:
                signal = Signal(
                    market_id=market.market_id,
                    bracket_id=bracket.bracket_id,
                    bracket_title=bracket.title,
                    direction="BUY_NO",
                    forecast_prob=forecast_prob,
                    market_price=no_price,  # Use NO ask price (what we actually pay)
                    raw_edge=raw_edge_no,
                    effective_edge=effective_edge_no,
                    forecast=forecast,
                    timestamp=datetime.utcnow(),
                    source="confident_no",
                    yes_token_id=bracket.yes_token_id,
                    no_token_id=bracket.no_token_id,
                    sigma_used=_sigma,
                )
                signals.append(signal)

    logger.info(f"Found {len(signals)} signals for market {market.title} "
                f"(forecast: {forecast.high_temp_c:.1f}±{forecast.uncertainty_c:.1f}°C, "
                f"city={city})")

    return signals
