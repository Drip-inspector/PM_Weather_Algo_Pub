"""Conservative NO strategy.

DISTANCE-PRIMARY approach:

1. Confident NO (distance >= 5°C):
   - Far from forecast = very unlikely outcome
   - Bet NO regardless of market price
   - Our forecast strongly disagrees with the bracket

2. Conservative NO (distance 2-5°C):
   - Moderate distance from forecast
   - Only if NO ask price is in range (0.70-0.90) — filters on execution cost
   - Balanced risk/reward
"""

from typing import List, Tuple

from loguru import logger

from ..core.models import Forecast, Market, Signal


def _is_city_in_season(city: str, target_date=None) -> bool:
    """Returns False if the target month is in the city's seasonal_blocks.

    Args:
        city: City name (any format — will be normalized to config key)
        target_date: Date to check (default: now UTC). Uses target month, not current.
    """
    from datetime import datetime, timezone
    if target_date is None:
        check_month = datetime.now(timezone.utc).month
    elif hasattr(target_date, 'month'):
        check_month = target_date.month
    else:
        check_month = datetime.now(timezone.utc).month

    # Normalize city name to config key format (e.g., "Los Angeles" -> "los_angeles")
    city_key = city.lower().replace(" ", "_").replace("-", "_")

    # Load seasonal_blocks from provider_routing.yaml
    try:
        from pathlib import Path
        import yaml
        routing_path = Path(__file__).parent.parent.parent / 'config' / 'provider_routing.yaml'
        with open(routing_path) as f:
            routing = yaml.safe_load(f)
        blocked = routing.get('seasonal_blocks', {}).get(city_key, [])
        return check_month not in blocked
    except Exception:
        return True  # Fail open -- don't block trading on config error


def find_conservative_no_opportunities(forecast: Forecast, market: Market, signals: List[Signal],
                                       distance_range: Tuple[float, float] = (2.0, 5.0),
                                       no_price_range: Tuple[float, float] = (0.70, 0.90)) -> List[Signal]:
    """Find NO opportunities based primarily on DISTANCE from forecast.

    Two strategies:

    1. Confident NO (distance >= 5°C):
       - Far from forecast = high confidence it won't happen
       - Our probability should be very low (< 10%)
       - Accept any price - distance is the primary signal

    2. Conservative NO (distance 2-5°C):
       - Moderate distance, need price confirmation
       - NO price in [0.70, 0.90] — filters on actual execution cost
       - Our probability significantly lower than market

    Args:
        forecast: Weather forecast
        market: Market object
        signals: List of all signals from edge calculator
        distance_range: (min, max) distance for conservative strategy
        no_price_range: (min, max) NO ask price for conservative strategy

    Returns:
        Filtered list of Signal objects sorted by effective edge
    """
    # Seasonal sigma block: skip cities in their high-sigma months
    # Use target_date month (not current month) to catch month-boundary edge case
    if not _is_city_in_season(market.city, getattr(market, 'target_date', None)):
        logger.debug(f"Skipping {market.city} — seasonal sigma block")
        return []

    # Skip new entries when primary provider unavailable (fallback only)
    if forecast and not getattr(forecast, 'is_primary_provider', True):
        logger.info(f"Skipping {market.city} entry — primary provider unavailable (fallback only)")
        return []

    opportunities = []

    for signal in signals:
        # Filter 1: Must be BUY_NO
        if signal.direction != "BUY_NO":
            continue

        # Find the bracket
        bracket = None
        for b in market.brackets:
            if b.bracket_id == signal.bracket_id:
                bracket = b
                break

        if bracket is None:
            continue

        # Convert bracket to Celsius to calculate distance
        min_c, max_c = bracket.to_celsius()

        # Calculate bracket center (handle unbounded)
        if min_c == float('-inf'):
            bracket_center = max_c  # Use the bound
        elif max_c == float('inf'):
            bracket_center = min_c  # Use the bound
        else:
            bracket_center = (min_c + max_c) / 2

        # Distance from forecast
        distance = abs(bracket_center - forecast.high_temp_c)

        # ONLY use CLOB prices - never fall back to stale API prices!
        # If we don't have CLOB prices, skip this bracket entirely
        if not bracket.yes_ask or not bracket.no_ask:
            logger.debug(f"Skipping {bracket.title} - no CLOB prices available")
            continue
        
        yes_price_actual = bracket.yes_ask
        no_price_actual = bracket.no_ask

        # ============================================================
        # STRATEGY A: CONFIDENT NO (distance >= 5°C)
        # ============================================================
        # Far from forecast = very unlikely to happen
        # Distance is the PRIMARY signal - price doesn't matter much
        # ============================================================
        if distance >= 5.0:
            # Our probability must be low (< 10%) for this to make sense
            if signal.forecast_prob < 0.10:
                opportunities.append(signal)
                logger.debug(f"Confident NO (far): {bracket.title}, "
                            f"distance={distance:.1f}°C, YES=${yes_price_actual:.2f}, NO=${no_price_actual:.2f}, "
                            f"our prob={signal.forecast_prob:.2%}, edge={signal.effective_edge:.2%}")
                continue

        # ============================================================
        # STRATEGY B: CONSERVATIVE NO (distance 2-5°C)
        # ============================================================
        # Moderate distance - need price confirmation
        # NO ask price in range — filters on actual execution cost
        # ============================================================
        if distance_range[0] <= distance < 5.0:
            # Check NO ask price is in target range (what we actually pay)
            if no_price_range[0] <= no_price_actual <= no_price_range[1]:
                # Our probability should be significantly lower than market's YES price
                if signal.forecast_prob < yes_price_actual:
                    opportunities.append(signal)
                    logger.debug(f"Conservative NO: {bracket.title}, "
                                f"distance={distance:.1f}°C, YES=${yes_price_actual:.2f}, NO=${no_price_actual:.2f}, "
                                f"our prob={signal.forecast_prob:.2%}, edge={signal.effective_edge:.2%}")

    # Sort by effective edge (highest first)
    opportunities.sort(key=lambda s: s.effective_edge, reverse=True)

    logger.info(f"Found {len(opportunities)} NO opportunities for {market.title}")

    return opportunities
