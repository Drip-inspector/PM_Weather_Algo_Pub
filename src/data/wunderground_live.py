"""Fetch LIVE/current temperature from Weather Underground.

This is different from historical - it gets the current temperature
which updates throughout the day.

Includes circuit breaker to prevent repeated failed scraping attempts.
"""

import aiohttp
from bs4 import BeautifulSoup
from loguru import logger
from typing import Dict, Optional
import re
from datetime import datetime, timedelta


# Circuit breaker state
_consecutive_failures = 0
_last_failure_time = None
_CIRCUIT_BREAKER_THRESHOLD = 5  # Trip after 5 consecutive failures
_CIRCUIT_BREAKER_RESET_MINUTES = 30  # Reset after 30 minutes


def _check_circuit_breaker() -> bool:
    """Check if circuit breaker is tripped.
    
    Returns True if we should skip the request (circuit is open).
    """
    global _consecutive_failures, _last_failure_time
    
    if _consecutive_failures >= _CIRCUIT_BREAKER_THRESHOLD:
        if _last_failure_time:
            elapsed = datetime.utcnow() - _last_failure_time
            if elapsed < timedelta(minutes=_CIRCUIT_BREAKER_RESET_MINUTES):
                return True  # Circuit still open
            else:
                # Reset circuit breaker
                logger.info("Wunderground circuit breaker reset after timeout")
                _consecutive_failures = 0
                _last_failure_time = None
    return False


def _record_success():
    """Record successful fetch, reset circuit breaker."""
    global _consecutive_failures, _last_failure_time
    _consecutive_failures = 0
    _last_failure_time = None


def _record_failure():
    """Record failed fetch, potentially trip circuit breaker."""
    global _consecutive_failures, _last_failure_time
    _consecutive_failures += 1
    _last_failure_time = datetime.utcnow()
    
    if _consecutive_failures == _CIRCUIT_BREAKER_THRESHOLD:
        logger.error(
            f"🚨 WUNDERGROUND CIRCUIT BREAKER TRIPPED after {_CIRCUIT_BREAKER_THRESHOLD} failures. "
            f"Will retry in {_CIRCUIT_BREAKER_RESET_MINUTES} minutes."
        )


async def fetch_current_temp(city_config: Dict) -> Optional[float]:
    """Fetch current temperature from Wunderground.
    
    Args:
        city_config: City configuration with icao, country, name, temp_unit
        
    Returns:
        Current temperature in Celsius, or None if failed
    """
    # Check circuit breaker first
    if _check_circuit_breaker():
        logger.debug(f"Wunderground circuit breaker open, skipping fetch for {city_config.get('name', 'unknown')}")
        return None
    
    try:
        icao = city_config["icao"]
        
        # Use ICAO code directly - most reliable format
        url = f"https://www.wunderground.com/weather/{icao}"
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=30) as response:
                if response.status != 200:
                    logger.warning(f"Wunderground current fetch failed: {response.status}")
                    return None
                
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                # Try multiple selectors for current temperature
                current_temp = None
                
                # Method 1: Look for current-temp class
                temp_elem = soup.find(class_=lambda c: c and 'current-temp' in c.lower() if c else False)
                if temp_elem:
                    temp_text = temp_elem.get_text(strip=True)
                    current_temp = parse_temp_string(temp_text)
                
                # Method 2: Look for temperature in hero/main display
                if current_temp is None:
                    for elem in soup.find_all(['span', 'div'], class_=lambda c: c and 'temp' in c.lower() if c else False):
                        temp_text = elem.get_text(strip=True)
                        parsed = parse_temp_string(temp_text)
                        if parsed is not None and -50 < parsed < 60:  # Reasonable temp range
                            current_temp = parsed
                            break
                
                # Method 3: Look for wu-value with temperature
                if current_temp is None:
                    for elem in soup.find_all('span', class_='wu-value'):
                        parent = elem.parent
                        if parent and 'temp' in str(parent.get('class', [])).lower():
                            temp_text = elem.get_text(strip=True)
                            current_temp = parse_temp_string(temp_text)
                            if current_temp is not None:
                                break
                
                if current_temp is not None:
                    # Wunderground shows Fahrenheit by default
                    # Always convert from F to C
                    current_temp_c = (current_temp - 32) * 5 / 9
                    
                    _record_success()  # Reset circuit breaker on success
                    logger.debug(f"Wunderground current temp for {city_config['name']}: {current_temp_c:.1f}C")
                    return current_temp_c
                else:
                    _record_failure()  # Increment failure count
                    logger.warning(f"Could not parse current temp from Wunderground for {city_config['name']}")
                    return None
                    
    except Exception as e:
        _record_failure()  # Increment failure count
        logger.error(f"Wunderground current temp error for {city_config.get('name', 'unknown')}: {e}")
        return None


def parse_temp_string(temp_str: str) -> Optional[float]:
    """Parse temperature from string like '75' or '24.5'."""
    match = re.search(r'(-?\d+\.?\d*)', temp_str)
    if match:
        return float(match.group(1))
    return None


def parse_market_date(bracket_title: str) -> Optional[datetime]:
    """Parse the resolution date from bracket title.
    
    Args:
        bracket_title: e.g., "Will the highest temperature in London be 7°C on February 18?"
        
    Returns:
        datetime date of resolution, or None if can't parse
    """
    # Match patterns like "on February 18" or "on January 5"
    match = re.search(r'on\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d+)', 
                      bracket_title, re.IGNORECASE)
    if match:
        month_name = match.group(1)
        day = int(match.group(2))
        
        # Map month name to number
        months = {
            'january': 1, 'february': 2, 'march': 3, 'april': 4,
            'may': 5, 'june': 6, 'july': 7, 'august': 8,
            'september': 9, 'october': 10, 'november': 11, 'december': 12
        }
        month = months.get(month_name.lower(), 1)
        
        # Assume current year, handle year boundary
        now = datetime.utcnow()
        year = now.year
        
        # If the date appears to be in the past (more than 30 days ago), assume next year
        try:
            market_date = datetime(year, month, day)
            if (now - market_date).days > 30:
                market_date = datetime(year + 1, month, day)
            return market_date
        except ValueError:
            return None
    return None


async def check_position_vs_current(position: Dict, city_config: Dict, buffer_c: float = 1.0) -> Dict:
    """Check if a position is at risk based on current Wunderground temperature.
    
    IMPORTANT: Only applies to SAME-DAY markets. For future markets, use forecast-based SL.
    
    Args:
        position: Position dict with bracket info
        city_config: City configuration
        buffer_c: Temperature buffer in Celsius (warn if within this of bracket)
        
    Returns:
        Dict with 'at_risk', 'current_temp', 'reason', 'action'
    """
    bracket_title = position.get('bracket_title', '')
    
    # Parse market date and check if it's today (in LOCAL time)
    market_date = parse_market_date(bracket_title)
    if market_date:
        from ..utils.timezone import get_local_date
        city_lon = city_config.get('lon', 0)
        local_today = get_local_date(city_lon)
        market_day = market_date.date()
        
        if market_day != local_today:
            # Not a same-day market - Wunderground SL doesn't apply
            return {
                'at_risk': False,
                'current_temp': None,
                'reason': f'Future market ({market_day}) - use forecast SL instead',
                'action': 'none'
            }
    
    current_temp = await fetch_current_temp(city_config)
    
    if current_temp is None:
        return {
            'at_risk': False,
            'current_temp': None,
            'reason': 'Could not fetch current temperature',
            'action': 'none'
        }
    
    # Parse bracket from position
    bracket_title = position.get('bracket_title', '')
    direction = position.get('direction', 'BUY_NO')
    
    # For BUY_NO positions, we lose if the bracket condition is TRUE
    # e.g., "Seoul >= 9C" - we lose if actual >= 9
    
    result = {
        'at_risk': False,
        'current_temp': current_temp,
        'reason': '',
        'action': 'hold'
    }
    
    if direction != 'BUY_NO':
        result['reason'] = 'Only BUY_NO positions supported for now'
        return result
    
    def is_fahrenheit_bracket(title):
        """Check if bracket uses Fahrenheit by looking near the number."""
        # Look for patterns like "76°F" or "76F" or "76-77°F"
        return bool(re.search(r'\d+\s*[°]?\s*F\b', title, re.IGNORECASE))
    
    is_fahrenheit = is_fahrenheit_bracket(bracket_title)
    
    # Parse bracket type and threshold
    if 'or higher' in bracket_title.lower() or '>=' in bracket_title:
        # Upper unbounded: "9C or higher" - we lose if temp >= 9
        match = re.search(r'(\d+)\s*[°]?[CF]?\s*or higher', bracket_title, re.IGNORECASE)
        if match:
            threshold = float(match.group(1))
            # Convert if Fahrenheit
            if is_fahrenheit:
                threshold_c = (threshold - 32) * 5 / 9
            else:
                threshold_c = threshold
            
            if current_temp >= threshold_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C >= threshold {threshold_c:.1f}C - ALREADY LOST'
                result['action'] = 'exit_immediately'
            elif current_temp >= threshold_c - buffer_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C approaching threshold {threshold_c:.1f}C'
                result['action'] = 'exit_warning'
    
    elif 'or below' in bracket_title.lower() or '<=' in bracket_title:
        # Lower unbounded: "3C or below" - we lose if temp <= 3
        match = re.search(r'(\d+)\s*[°]?[CF]?\s*or below', bracket_title, re.IGNORECASE)
        if match:
            threshold = float(match.group(1))
            if 'F' in bracket_title.upper():
                threshold_c = (threshold - 32) * 5 / 9
            else:
                threshold_c = threshold
            
            if current_temp <= threshold_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C <= threshold {threshold_c:.1f}C - ALREADY LOST'
                result['action'] = 'exit_immediately'
            elif current_temp <= threshold_c + buffer_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C approaching threshold {threshold_c:.1f}C'
                result['action'] = 'exit_warning'
    
    elif 'between' in bracket_title.lower():
        # Range bracket: "between 76-77F" - we lose if temp is in range
        match = re.search(r'between\s*(\d+)[-–](\d+)\s*[°]?([CF])?', bracket_title, re.IGNORECASE)
        if match:
            low = float(match.group(1))
            high = float(match.group(2))
            unit = match.group(3) or 'F'
            
            if unit.upper() == 'F':
                low_c = (low - 32) * 5 / 9
                high_c = (high - 32) * 5 / 9
            else:
                low_c, high_c = low, high
            
            if low_c <= current_temp <= high_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C is IN bracket [{low_c:.1f}, {high_c:.1f}]C - AT RISK'
                result['action'] = 'exit_immediately'
            elif low_c - buffer_c <= current_temp <= high_c + buffer_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C near bracket [{low_c:.1f}, {high_c:.1f}]C'
                result['action'] = 'exit_warning'
    
    else:
        # Single degree: "9C on February" - we lose if temp rounds to 9
        match = re.search(r'be\s*(\d+)\s*[°]?([CF])?(?:\s+on|\s*$)', bracket_title, re.IGNORECASE)
        if match:
            target = float(match.group(1))
            unit = match.group(2) or 'C'
            
            if unit.upper() == 'F':
                target_c = (target - 32) * 5 / 9
            else:
                target_c = target
            
            # Single degree means it rounds to this value
            if abs(current_temp - target_c) < 0.5:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C would round to {target_c:.0f}C - AT RISK'
                result['action'] = 'exit_immediately'
            elif abs(current_temp - target_c) < buffer_c:
                result['at_risk'] = True
                result['reason'] = f'Current {current_temp:.1f}C near target {target_c:.0f}C'
                result['action'] = 'exit_warning'
    
    if not result['at_risk']:
        result['reason'] = f'Current {current_temp:.1f}C is safe'
    
    return result
