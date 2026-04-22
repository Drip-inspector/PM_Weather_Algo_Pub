"""Fetch hourly/current temperature observations.

For same-day markets, we need actual observed temps, not just forecasts.
Uses Open-Meteo's historical API which includes today's hours.
"""

import aiohttp
from datetime import datetime, timezone, timedelta
from typing import Dict, Optional, Tuple
from loguru import logger


async def get_observed_max_today(lat: float, lon: float, target_date: Optional[datetime] = None) -> Tuple[Optional[float], Optional[datetime]]:
    """Get the maximum observed temperature so far today (LOCAL time).
    
    Uses Open-Meteo's historical/forecast API which includes past hours.
    
    Args:
        lat: Latitude
        lon: Longitude
        target_date: The market's target date (optional, uses local today if not provided)
        
    Returns:
        (max_temp_c, timestamp_of_max) or (None, None) if failed
    """
    try:
        from ..utils.timezone import get_local_date, get_local_hour
        
        # Use LOCAL date for the city, not UTC
        local_today = get_local_date(lon)
        
        # If target_date is provided and doesn't match local today, return None
        # (shouldn't fetch observations for a different day)
        if target_date is not None:
            target = target_date.date() if hasattr(target_date, 'date') else target_date
            if target != local_today:
                logger.debug(f"Target {target} != local today {local_today}, skipping observations")
                return None, None
        
        today_str = local_today.strftime("%Y-%m-%d")
        local_hour = get_local_hour(lon)
        
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            f"&hourly=temperature_2m"
            f"&start_date={today_str}&end_date={today_str}"
            f"&timezone=auto"  # Use auto timezone based on coordinates
        )
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=30) as response:
                if response.status != 200:
                    logger.warning(f"Open-Meteo hourly fetch failed: {response.status}")
                    return None, None
                
                data = await response.json()
                
        hourly = data.get("hourly", {})
        times = hourly.get("time", [])
        temps = hourly.get("temperature_2m", [])
        
        if not times or not temps:
            return None, None
        
        # Filter to hours that have already passed (in LOCAL time)
        current_hour = local_hour
        
        observed_temps = []
        observed_times = []
        
        for i, (time_str, temp) in enumerate(zip(times, temps)):
            hour = int(time_str.split("T")[1].split(":")[0])
            if hour <= current_hour and temp is not None:
                observed_temps.append(temp)
                observed_times.append(time_str)
        
        if not observed_temps:
            return None, None
        
        max_temp = max(observed_temps)
        max_idx = observed_temps.index(max_temp)
        max_time = datetime.fromisoformat(observed_times[max_idx].replace("Z", "+00:00"))
        
        logger.debug(f"Observed max so far today: {max_temp:.1f}°C at {max_time}")
        
        return max_temp, max_time
        
    except Exception as e:
        logger.error(f"Failed to get hourly observations: {e}")
        return None, None


async def get_current_temp(lat: float, lon: float) -> Optional[float]:
    """Get current temperature from Open-Meteo.
    
    Args:
        lat: Latitude
        lon: Longitude
        
    Returns:
        Current temperature in Celsius, or None if failed
    """
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            f"&current=temperature_2m"
        )
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=30) as response:
                if response.status != 200:
                    return None
                
                data = await response.json()
        
        current = data.get("current", {})
        temp = current.get("temperature_2m")
        
        return temp
        
    except Exception as e:
        logger.error(f"Failed to get current temp: {e}")
        return None


async def cross_check_with_wunderground(
    city_config: Dict,
    api_temp: float,
    threshold_c: float = 2.0
) -> Tuple[bool, Optional[float], str]:
    """Cross-check our API temp against Wunderground.
    
    Args:
        city_config: City configuration with ICAO code
        api_temp: Temperature from our weather API
        threshold_c: Alert if difference exceeds this
        
    Returns:
        (match, wunderground_temp, message)
    """
    from .wunderground_live import fetch_current_temp
    
    try:
        wg_temp = await fetch_current_temp(city_config)
        
        if wg_temp is None:
            return True, None, "Wunderground unavailable"
        
        diff = abs(api_temp - wg_temp)
        
        if diff > threshold_c:
            msg = (
                f"TEMP MISMATCH: API={api_temp:.1f}°C vs "
                f"Wunderground={wg_temp:.1f}°C (diff={diff:.1f}°C)"
            )
            logger.warning(msg)
            return False, wg_temp, msg
        else:
            msg = f"Temps match: API={api_temp:.1f}°C, WG={wg_temp:.1f}°C"
            logger.debug(msg)
            return True, wg_temp, msg
            
    except Exception as e:
        logger.error(f"Wunderground cross-check failed: {e}")
        return True, None, f"Cross-check error: {e}"
