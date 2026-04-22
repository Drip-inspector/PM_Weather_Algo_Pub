"""Timezone utilities for local time calculations.

Weather markets resolve based on LOCAL time in each city, not UTC.
This module provides consistent local time calculations.
"""

from datetime import datetime, timezone, timedelta, date
from typing import Optional


def get_tz_offset_hours(lon: float) -> int:
    """Estimate timezone offset from longitude.
    
    UTC offset ≈ longitude / 15
    This is approximate but accurate enough for our cities.
    
    Examples:
        NYC (lon=-74): offset = -5 (EST)
        London (lon=0): offset = 0 (UTC)
        Seoul (lon=127): offset = +8 (close to KST +9)
    """
    return round(lon / 15)


def get_local_now(lon: float) -> datetime:
    """Get current local time for a location.
    
    Args:
        lon: Longitude of the city
        
    Returns:
        Datetime in approximate local time (timezone-naive)
    """
    tz_offset_hours = get_tz_offset_hours(lon)
    return datetime.now(timezone.utc) + timedelta(hours=tz_offset_hours)


def get_local_date(lon: float) -> date:
    """Get current local date for a location.
    
    Args:
        lon: Longitude of the city
        
    Returns:
        Local date
    """
    return get_local_now(lon).date()


def get_local_hour(lon: float) -> int:
    """Get current local hour for a location.
    
    Args:
        lon: Longitude of the city
        
    Returns:
        Local hour (0-23)
    """
    return get_local_now(lon).hour


def is_same_local_day(target_date: date, lon: float) -> bool:
    """Check if target_date is the same as local today.
    
    Args:
        target_date: The market's target date
        lon: Longitude of the city
        
    Returns:
        True if target_date matches local today
    """
    local_today = get_local_date(lon)
    return target_date == local_today


def is_local_past(target_date: date, lon: float) -> bool:
    """Check if target_date is in the past (local time).
    
    Args:
        target_date: The market's target date
        lon: Longitude of the city
        
    Returns:
        True if target_date is before local today
    """
    local_today = get_local_date(lon)
    return target_date < local_today
