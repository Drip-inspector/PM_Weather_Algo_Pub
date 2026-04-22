"""Fetch current forecasts for all cities using their assigned providers."""

import asyncio
import os
import aiohttp
from datetime import datetime, date

# Provider assignments from provider_routing.yaml
CITY_PROVIDERS = {
    # ICON cities
    'seattle': ('icon_seamless', 47.6062, -122.3321),
    'new_york': ('icon_seamless', 40.7128, -74.0060),
    'toronto': ('icon_seamless', 43.6532, -79.3832),
    'chicago': ('icon_seamless', 41.8781, -87.6298),
    'atlanta': ('icon_seamless', 33.7490, -84.3880),
    'dallas': ('icon_seamless', 32.7767, -96.7970),
    'los_angeles': ('icon_seamless', 34.0522, -118.2437),
    # GFS cities
    'miami': ('gfs_seamless', 25.7617, -80.1918),
    'seoul': ('gfs_seamless', 37.5665, 126.9780),
    # Visual Crossing cities
    'london': ('visual_crossing', 51.5074, -0.1278),
    'buenos_aires': ('visual_crossing', -34.6037, -58.3816),
    # Open-Meteo default cities
    'wellington': ('open_meteo', -41.2866, 174.7756),
    'ankara': ('open_meteo', 39.9334, 32.8597),
}

VC_API_KEY = os.environ.get("VISUAL_CROSSING_API_KEY", "")

async def fetch_open_meteo(session, city, lat, lon, model, target_date):
    """Fetch from Open-Meteo API."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max",
        "timezone": "UTC",
        "start_date": target_date.isoformat(),
        "end_date": target_date.isoformat(),
    }
    if model:
        params["models"] = model
    
    async with session.get(url, params=params) as resp:
        if resp.status == 200:
            data = await resp.json()
            temps = data.get("daily", {}).get("temperature_2m_max", [])
            if temps:
                return temps[0]
    return None

async def fetch_visual_crossing(session, lat, lon, target_date):
    """Fetch from Visual Crossing API."""
    date_str = target_date.isoformat()
    url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{lat},{lon}/{date_str}"
    params = {
        "unitGroup": "metric",
        "include": "days",
        "key": VC_API_KEY,
        "contentType": "json",
    }
    
    async with session.get(url, params=params) as resp:
        if resp.status == 200:
            data = await resp.json()
            days = data.get("days", [])
            if days:
                return days[0].get("tempmax")
    return None

async def fetch_all():
    """Fetch forecasts for all cities."""
    target_date = date(2026, 2, 16)
    results = []
    
    async with aiohttp.ClientSession() as session:
        for city, (provider, lat, lon) in CITY_PROVIDERS.items():
            try:
                if provider == 'icon_seamless':
                    temp = await fetch_open_meteo(session, city, lat, lon, 'icon_seamless', target_date)
                elif provider == 'gfs_seamless':
                    temp = await fetch_open_meteo(session, city, lat, lon, 'gfs_seamless', target_date)
                elif provider == 'visual_crossing':
                    temp = await fetch_visual_crossing(session, lat, lon, target_date)
                elif provider == 'open_meteo':
                    temp = await fetch_open_meteo(session, city, lat, lon, None, target_date)
                else:
                    temp = None
                
                if temp is not None:
                    temp_f = temp * 9/5 + 32
                    results.append((city, provider, temp, temp_f))
                else:
                    results.append((city, provider, None, None))
                    
            except Exception as e:
                print(f"Error fetching {city}: {e}")
                results.append((city, provider, None, None))
    
    # Sort by city name
    results.sort(key=lambda x: x[0])
    
    print(f"\nForecasts for {target_date} (High Temp):\n")
    print(f"{'City':<15} | {'Provider':<16} | {'°C':>6} | {'°F':>6}")
    print("-" * 50)
    for city, provider, temp_c, temp_f in results:
        if temp_c is not None:
            print(f"{city:<15} | {provider:<16} | {temp_c:>5.1f}° | {temp_f:>5.1f}°")
        else:
            print(f"{city:<15} | {provider:<16} | {'N/A':>6} | {'N/A':>6}")

if __name__ == "__main__":
    asyncio.run(fetch_all())
