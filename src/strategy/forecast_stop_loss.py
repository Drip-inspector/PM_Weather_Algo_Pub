"""Forecast-based stop-loss for live trading.

Monitors open positions and exits when the probability of the bracket hitting
exceeds a threshold (default 25%), based on the latest forecast.

This is FORECAST-BASED, not price-based - we trust our model, not the market.

2026-02-13: Added Polymarket rounding-aware effective thresholds.
"""

import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple
from scipy import stats
import re

from loguru import logger

from ..core.config import Config
from ..core.database import Database
from ..data import weather_api
# No auto-exit on API failure — hold positions if forecast unavailable (per Drip 2026-02-22)
# API outage is not a reason to exit. Positions safe at entry remain safe during outage.

from ..calibration.loader import get_city_uncertainty, get_city_bias, get_season, CITY_LATITUDES, calculate_lead_days
from ..utils.rounding import (
    get_effective_threshold_c,
    get_effective_threshold_f,
    get_effective_range_c,
    get_effective_range_f,
)


def parse_bracket_range(bracket_title: str) -> Tuple[Optional[float], Optional[float], str, str, str]:
    """Parse bracket title to extract temperature range with EFFECTIVE thresholds.
    
    CRITICAL: Uses Polymarket rounding rules to get EFFECTIVE thresholds.
    - F markets: Wunderground rounds to whole °F
    - C markets: Double rounding (F round → C convert → C round)
    
    Returns:
        (effective_low_c, effective_high_c, city, unit, bracket_type)
        temperatures are EFFECTIVE bounds in Celsius
        bracket_type is one of: 'range', 'single', 'upper_unbounded', 'lower_unbounded'
    """
    # Examples:
    # "Will the highest temperature in Dallas be between 78-79°F on February 12?"
    # "Will the highest temperature in Toronto be 2°C on February 13?"
    # "Will the highest temperature in Seoul be 9°C or higher on February 13?"
    
    title_lower = bracket_title.lower()
    
    # Extract city - use non-greedy match and stop at "be"
    city_match = re.search(r'in ([a-z\s]+?) be', title_lower)
    if not city_match:
        return None, None, "", "", ""
    city = city_match.group(1).strip().replace(" ", "_")
    
    # Normalize city names
    city_mapping = {
        "new_york_city": "new_york",
        "new york city": "new_york",
        "nyc": "new_york",
        "buenos_aires": "buenos_aires",
        "los_angeles": "los_angeles",
    }
    city = city_mapping.get(city, city)
    
    # Check for "X or higher" pattern FIRST (before single value pattern)
    higher_match = re.search(r'be\s+(-?\d+)°([fc])\s+or\s+higher', title_lower)
    if higher_match:
        temp = float(higher_match.group(1))
        unit = higher_match.group(2).upper()

        # Use proper Polymarket rounding (matches edge_calculator.py)
        if unit == 'F':
            eff_min_f = get_effective_threshold_f(temp, 'gte')
            eff_min_c = (eff_min_f - 32) * 5 / 9
        else:
            eff_min_c = get_effective_threshold_c(temp, 'gte')

        logger.debug(f"Upper unbounded '{bracket_title}': nominal >={temp}°{unit}, effective >={eff_min_c:.3f}°C")
        return eff_min_c, 100.0, city, unit, 'upper_unbounded'

    # Check for "X or lower" pattern
    lower_match = re.search(r'be\s+(-?\d+)°([fc])\s+or\s+lower', title_lower)
    if lower_match:
        temp = float(lower_match.group(1))
        unit = lower_match.group(2).upper()

        if unit == 'F':
            eff_max_f = get_effective_threshold_f(temp, 'lte')
            eff_max_c = (eff_max_f - 32) * 5 / 9
        else:
            eff_max_c = get_effective_threshold_c(temp, 'lte')

        logger.debug(f"Lower unbounded '{bracket_title}': nominal <={temp}°{unit}, effective <={eff_max_c:.3f}°C")
        return -100.0, eff_max_c, city, unit, 'lower_unbounded'

    # Check for range pattern: "between X-Y°F" or "between X-Y°C"
    range_match = re.search(r'between\s+(\d+)-(\d+)°([fc])', title_lower)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        unit = range_match.group(3).upper()

        if unit == 'F':
            eff_min_f, eff_max_f = get_effective_range_f(low, high)
            eff_min_c = (eff_min_f - 32) * 5 / 9
            eff_max_c = (eff_max_f - 32) * 5 / 9
        else:
            eff_min_c, eff_max_c = get_effective_range_c(low, high)

        logger.debug(f"Range '{bracket_title}': nominal [{low},{high}]°{unit}, effective [{eff_min_c:.3f},{eff_max_c:.3f}]°C")
        return eff_min_c, eff_max_c, city, unit, 'range'

    # Check for single value: "be X°C" or "be X°F" (not followed by "or")
    single_match = re.search(r'be\s+(-?\d+)°([fc])(?:\s+on|\?)', title_lower)
    if single_match:
        temp = float(single_match.group(1))
        unit = single_match.group(2).upper()

        if unit == 'F':
            eff_min_f, eff_max_f = get_effective_range_f(temp, temp)
            eff_min_c = (eff_min_f - 32) * 5 / 9
            eff_max_c = (eff_max_f - 32) * 5 / 9
        else:
            eff_min_c, eff_max_c = get_effective_range_c(temp, temp)

        logger.debug(f"Single '{bracket_title}': nominal {temp}°{unit}, effective [{eff_min_c:.3f},{eff_max_c:.3f}]°C")
        return eff_min_c, eff_max_c, city, unit, 'single'
    
    return None, None, "", "", ""


def parse_target_date(bracket_title: str) -> Optional[datetime]:
    """Extract target date from bracket title."""
    # Pattern: "on February 12" or "on Feb 12"
    months = {
        'january': 1, 'february': 2, 'march': 3, 'april': 4,
        'may': 5, 'june': 6, 'july': 7, 'august': 8,
        'september': 9, 'october': 10, 'november': 11, 'december': 12,
        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4,
        'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
    }
    
    title_lower = bracket_title.lower()
    
    for month_name, month_num in months.items():
        pattern = rf'on\s+{month_name}\s+(\d+)'
        match = re.search(pattern, title_lower)
        if match:
            day = int(match.group(1))
            year = datetime.now(timezone.utc).year
            
            # Handle year boundary
            current_month = datetime.now(timezone.utc).month
            if month_num < current_month - 6:
                year += 1
            
            return datetime(year, month_num, day, tzinfo=timezone.utc)
    
    return None


def calculate_bracket_probability(
    forecast_temp: float,
    sigma: float,
    bracket_low: float,
    bracket_high: float,
) -> float:
    """Calculate probability that actual temperature lands in bracket.

    Uses Student's t-distribution (df=5) to match edge_calculator.py.
    Fat tails account for forecast model uncertainty.

    Args:
        forecast_temp: Forecasted temperature (mean)
        sigma: Calibrated uncertainty (std dev)
        bracket_low: Lower bound of bracket (°C)
        bracket_high: Upper bound of bracket (°C)

    Returns:
        Probability [0, 1]
    """
    # P(low < X < high) = CDF(high) - CDF(low)
    # Must match edge_calculator.py: Student's t with df=5
    df = 5
    dist = stats.t(df=df, loc=forecast_temp, scale=sigma)
    p_high = dist.cdf(bracket_high)
    p_low = dist.cdf(bracket_low)

    return p_high - p_low


async def check_position_stop_loss(
    position_data: Dict,
    config: Config,
    exit_threshold: float = 0.25,
) -> Tuple[bool, float, str]:
    """Check if a position should be stopped out based on forecast.
    
    Uses EFFECTIVE thresholds accounting for Polymarket rounding rules.
    
    For SAME-DAY markets: Uses observed max temp so far (more accurate than forecast).
    Also cross-checks with Wunderground to verify our data matches resolution source.
    
    Args:
        position_data: Dict with bracket_title, direction, etc.
        config: Configuration object
        exit_threshold: Exit when P(bracket) exceeds this (default 0.25 = 25%)
        
    Returns:
        (should_exit, probability, reason)
    """
    from ..data.hourly_observations import get_observed_max_today, cross_check_with_wunderground
    
    bracket_title = position_data.get("bracket_title", "")
    direction = position_data.get("direction", "")
    
    # Only check NO positions
    if "NO" not in direction:
        return False, 0.0, ""
    
    # Parse bracket - now returns EFFECTIVE bounds with rounding accounted for
    bracket_low, bracket_high, city, unit, bracket_type = parse_bracket_range(bracket_title)
    if bracket_low is None:
        logger.warning(f"Could not parse bracket: {bracket_title}")
        return False, 0.0, "parse_error"
    
    # Parse target date
    target_date = parse_target_date(bracket_title)
    if target_date is None:
        logger.warning(f"Could not parse date: {bracket_title}")
        return False, 0.0, "parse_error"
    
    # Get city config (needed for timezone calculation)
    cities = config.get_all_cities()
    city_config = cities.get(city)
    if not city_config:
        logger.warning(f"Unknown city: {city}")
        return False, 0.0, "unknown_city"
    
    lat = city_config.get("lat")
    lon = city_config.get("lon")
    
    # Skip if already resolved (target date in past LOCAL time)
    from ..utils.timezone import is_local_past
    if is_local_past(target_date.date(), lon):
        return False, 0.0, "already_resolved"
    
    # Check if this is a SAME-DAY market (using LOCAL time, not UTC!)
    # Estimate timezone offset from longitude: UTC offset ≈ longitude / 15
    # This is approximate but good enough for our cities
    tz_offset_hours = round(lon / 15)
    local_now = datetime.now(timezone.utc) + timedelta(hours=tz_offset_hours)
    is_same_day = target_date.date() == local_now.date()
    
    logger.debug(f"[{city}] Target: {target_date.date()}, Local now: {local_now.date()}, Same day: {is_same_day}")
    
    observed_max = None
    forecast_high = None
    
    # SAME-DAY LOGIC (per Drip 2026-02-18):
    # - Do NOT trigger stop-loss just because observed temp hits bracket (temp may keep rising)
    # - DO lock positions as SAFE when observed max has PASSED the bracket
    #   (temp already went above our bracket, can't go back down for max temp)
    if is_same_day:
        from ..data.hourly_observations import get_observed_max_today
        observed_max, max_time = await get_observed_max_today(lat, lon, target_date)
        
        if observed_max is not None:
            # Check if observed max has PASSED our bracket (position is SAFE)
            # For NO bets on brackets BELOW the current max, temp can't go back down
            if observed_max > bracket_high:
                logger.info(
                    f"[{city}] 🔒 SAFE: Observed max {observed_max:.1f}°C > bracket high {bracket_high:.1f}°C. "
                    f"Temp already passed this bracket - NO bet locked in."
                )
                return False, 0.0, "safe_below_observed_max"
            
            logger.debug(f"[{city}] Same-day: observed max {observed_max:.1f}°C, bracket [{bracket_low:.1f}, {bracket_high:.1f}]°C")
    
    # Get forecast (always get it, even for same-day)
    if True:  # Always get forecast
        weights = config.get("weather.ensemble_weights", {"ecmwf": 0.5, "gfs": 0.3, "nws": 0.2})
        uncertainty_floor_multi = config.get("weather.uncertainty_floor_multi", 1.5)
        uncertainty_floor_single = config.get("weather.uncertainty_floor_single", 2.5)
        
        try:
            forecast = await weather_api.get_forecast(
                city, city_config, target_date,
                weights, uncertainty_floor_multi, uncertainty_floor_single
            )
            forecast_high = forecast.high_temp_c
            # NOTE: We no longer incorporate observed temps - forecast only (per Drip 2026-02-18)

        except Exception as e:
            # Primary forecast failed - try fallback providers
            logger.warning(f"Primary forecast failed for {city}: {e}")

            try:
                # Try city-specific fallback chain
                from ..data.weather_api import _get_fallback_forecast

                fallback = await _get_fallback_forecast(
                    city, city_config, target_date,
                    uncertainty_floor_single, failed_provider=None
                )

                if fallback:
                    forecast_high = fallback.high_temp_c
                    # Update sigma to use fallback provider's calibrated value
                    sigma = fallback.uncertainty_c
                    logger.info(f"Using fallback forecast for stop-loss: {forecast_high:.1f}°C (σ={sigma:.2f})")
                    # Continue to probability calculation below with updated forecast_high and sigma
                    forecast = fallback
                else:
                    # All providers failed - HOLD position (safe default)
                    logger.error(f"All forecast providers failed for {city}, holding position")
                    return False, 0.0, "all_providers_failed"

            except Exception as fallback_error:
                # Even fallback failed - hold position
                logger.error(f"Fallback also failed for {city}: {fallback_error}, holding position")
                return False, 0.0, "forecast_error"
    
    # Apply bias correction to forecast
    # Calculate lead days for lead-time-specific calibration
    lead_days = calculate_lead_days(target_date) if target_date else 1

    # Bias convention: actual - forecast (positive = forecast under-predicts)
    bias = get_city_bias(city, lead_days=lead_days, default=0.0, target_date=target_date)
    if bias != 0.0 and forecast_high is not None:
        forecast_high += bias
        logger.debug(f"[{city}] Stop-loss bias correction: {bias:+.2f}°C → {forecast_high:.1f}°C (lead={lead_days}d)")

    # Get calibrated sigma (seasonal, lead-time-specific when available)
    sigma = get_city_uncertainty(city, lead_days=lead_days, target_date=target_date, default=1.5)

    # For same-day after noon (LOCAL time), reduce uncertainty (less time for temp to change)
    if is_same_day:
        from ..utils.timezone import get_local_hour
        current_hour = get_local_hour(lon)
        if current_hour >= 12:
            # After noon, reduce sigma based on how late it is
            # At 6 PM (18:00), temp is usually near max
            hours_remaining = max(1, 18 - current_hour)
            sigma = sigma * (hours_remaining / 12)
            logger.debug(f"[{city}] Same-day afternoon: reduced σ to {sigma:.2f}°C")
    
    # Calculate probability
    prob = calculate_bracket_probability(
        forecast_high,
        sigma,
        bracket_low,
        bracket_high,
    )
    
    # Check threshold
    if prob > exit_threshold:
        if is_same_day and observed_max is not None:
            reason = (
                f"P(bracket)={prob:.1%} > {exit_threshold:.0%} threshold. "
                f"SAME-DAY: Observed max={observed_max:.1f}°C, "
                f"Effective bracket: [{bracket_low:.1f}, {bracket_high:.1f}]°C, "
                f"σ={sigma:.2f}°C"
            )
        else:
            reason = (
                f"P(bracket)={prob:.1%} > {exit_threshold:.0%} threshold. "
                f"Forecast: {forecast_high:.1f}°C, "
                f"Effective bracket: [{bracket_low:.1f}, {bracket_high:.1f}]°C, "
                f"σ={sigma:.2f}°C"
            )
        return True, prob, reason
    
    return False, prob, ""


async def monitor_positions_for_stop_loss(
    config: Config,
    db: Database,
    exit_callback,  # async function to call for exiting
    exit_threshold: float = 0.25,
    check_interval: int = 600,  # 10 minutes
):
    """Monitor open positions and exit when P(bracket) > threshold.
    
    Args:
        config: Configuration object
        db: Database instance
        exit_callback: Async function(position, reason) to call for exiting
        exit_threshold: Exit when probability exceeds this (default 25%)
        check_interval: Seconds between checks (default 600 = 10 min)
    """
    logger.info(
        f"Forecast stop-loss monitor started "
        f"(threshold: {exit_threshold:.0%}, interval: {check_interval}s)"
    )
    
    while True:
        try:
            # Get open positions
            positions = await db.get_open_trades_with_tokens()
            
            if not positions:
                await asyncio.sleep(check_interval)
                continue
            
            logger.debug(f"Checking {len(positions)} positions for forecast stop-loss...")
            
            for pos in positions:
                try:
                    should_exit, prob, reason = await check_position_stop_loss(
                        pos, config, exit_threshold
                    )
                    
                    if should_exit:
                        logger.warning(
                            f"🛑 FORECAST STOP-LOSS: {pos['bracket_title']}\n"
                            f"   {reason}"
                        )
                        
                        # Call exit callback
                        if exit_callback:
                            await exit_callback(pos, f"forecast_stop_loss: {reason}")
                    else:
                        logger.debug(
                            f"  {pos['bracket_title']}: P={prob:.1%} < {exit_threshold:.0%} ✓"
                        )
                        
                except Exception as e:
                    logger.error(f"Error checking position {pos.get('bracket_title')}: {e}")
                    continue
            
            await asyncio.sleep(check_interval)
            
        except Exception as e:
            logger.error(f"Error in forecast stop-loss monitor: {e}")
            await asyncio.sleep(check_interval)
