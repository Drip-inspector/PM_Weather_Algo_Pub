"""Weather Underground scraper for actual temperatures."""

from datetime import datetime
from typing import Dict, Optional

import aiohttp
from bs4 import BeautifulSoup
from loguru import logger


async def scrape_actual_temp(city_config: Dict, date: datetime) -> Optional[float]:
    """Scrape actual high temperature from Weather Underground.

    Args:
        city_config: City configuration dict
        date: Date to scrape

    Returns:
        High temperature in Celsius or None if failed
    """
    try:
        country = city_config.get("country", "us")
        city_name = city_config["name"].lower().replace(" ", "-")
        icao = city_config["icao"]

        # Build URL
        date_str = date.strftime("%Y-%m-%d")
        url = f"https://www.wunderground.com/history/daily/{country}/{city_name}/{icao}/date/{date_str}"

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as response:
                if response.status != 200:
                    logger.error(f"Wunderground scrape failed: {response.status}")
                    return None

                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')

                # Try to find high temperature
                # Wunderground structure may vary, try multiple selectors
                high_temp = None

                # Method 1: Look for "High Temperature" label
                for elem in soup.find_all(text=lambda t: t and "High Temperature" in t):
                    parent = elem.parent
                    if parent:
                        # Find nearby temperature value
                        temp_elem = parent.find_next("span", class_=lambda c: c and "temp" in c.lower())
                        if temp_elem:
                            temp_text = temp_elem.get_text(strip=True)
                            high_temp = parse_temp_string(temp_text)
                            break

                # Method 2: Look in summary table
                if high_temp is None:
                    table = soup.find("table", class_=lambda c: c and "history" in c.lower())
                    if table:
                        for row in table.find_all("tr"):
                            cells = row.find_all("td")
                            if len(cells) >= 2:
                                label = cells[0].get_text(strip=True).lower()
                                if "high" in label:
                                    temp_text = cells[1].get_text(strip=True)
                                    high_temp = parse_temp_string(temp_text)
                                    break

                if high_temp is not None:
                    # Convert to Celsius if needed
                    temp_unit = city_config.get("temp_unit", "F")
                    if temp_unit == "F":
                        high_temp_c = (high_temp - 32) * 5 / 9
                    else:
                        high_temp_c = high_temp

                    logger.info(f"Scraped actual temp for {city_config['name']} on {date.date()}: {high_temp_c:.1f}°C")
                    return high_temp_c
                else:
                    logger.warning(f"Could not find high temperature in Wunderground HTML for {city_config['name']}")
                    return None

    except Exception as e:
        logger.error(f"Wunderground scrape error: {e}")
        return None


def parse_temp_string(temp_str: str) -> Optional[float]:
    """Parse temperature from string like "75°F" or "24°C".

    Args:
        temp_str: Temperature string

    Returns:
        Temperature value or None
    """
    import re

    match = re.search(r'(-?\d+\.?\d*)', temp_str)
    if match:
        return float(match.group(1))
    return None


async def get_actual_temp_with_fallback(city: str, city_config: Dict, date: datetime) -> Optional[float]:
    """Get actual temperature with fallback to Open-Meteo historical.

    Args:
        city: City name
        city_config: City configuration
        date: Date to fetch

    Returns:
        Actual temperature in Celsius or None
    """
    # Try Wunderground first
    temp = await scrape_actual_temp(city_config, date)

    if temp is not None:
        return temp

    # Fallback to Open-Meteo historical
    logger.info(f"Falling back to Open-Meteo historical for {city}")

    try:
        lat = city_config["lat"]
        lon = city_config["lon"]
        date_str = date.strftime("%Y-%m-%d")

        url = "https://archive-api.open-meteo.com/v1/archive"
        params = {
            "latitude": lat,
            "longitude": lon,
            "start_date": date_str,
            "end_date": date_str,
            "daily": "temperature_2m_max",
            "timezone": "UTC"
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"Open-Meteo historical fetch failed: {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                temps = daily.get("temperature_2m_max", [])

                if temps:
                    temp_c = temps[0]
                    logger.info(f"Retrieved historical temp for {city}: {temp_c:.1f}°C")
                    return temp_c
                else:
                    return None

    except Exception as e:
        logger.error(f"Open-Meteo historical fetch error: {e}")
        return None
