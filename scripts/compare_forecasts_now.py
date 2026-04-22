#!/usr/bin/env python3
"""Compare our current forecasts to live Wunderground temperatures."""

import requests
import yaml
from datetime import datetime, timezone
import json

# Load cities
with open('config/cities.yaml') as f:
    cities_data = yaml.safe_load(f)['cities']

print("=" * 80)
print("FORECAST vs WUNDERGROUND CURRENT TEMP COMPARISON")
print(f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
print("=" * 80)

def get_openmeteo_forecast(lat, lon, is_fahrenheit=True):
    """Get current temp and forecasts from Open-Meteo (GFS+HRRR blend)."""
    url = "https://api.open-meteo.com/v1/gfs"  # GFS+HRRR blend for US
    params = {
        'latitude': lat,
        'longitude': lon,
        'current': 'temperature_2m',
        'hourly': 'temperature_2m',
        'temperature_unit': 'fahrenheit' if is_fahrenheit else 'celsius',
        'timezone': 'auto',
        'forecast_days': 3
    }
    resp = requests.get(url, params=params)
    data = resp.json()
    current = data.get('current', {}).get('temperature_2m')
    
    # Get forecasts
    hourly = data.get('hourly', {})
    temps = hourly.get('temperature_2m', [])
    times = hourly.get('time', [])
    
    results = {'current': current}
    
    # Get highs for today and next 2 days
    for day_offset in range(3):
        target_date = (datetime.now(timezone.utc) + 
                      __import__('datetime').timedelta(days=day_offset)).strftime('%Y-%m-%d')
        day_temps = [t for time, t in zip(times, temps) if time.startswith(target_date)]
        if day_temps:
            results[f'day_{day_offset}_high'] = max(day_temps)
    
    return results

print("\n{:<15} {:>10} {:>10} {:>10} {:>10}".format(
    "City", "Current", "Today Hi", "Tmrw Hi", "Day+2 Hi"))
print("-" * 60)

for city_key, city in cities_data.items():
    try:
        is_f = city['temp_unit'] == 'F'
        unit = "°F" if is_f else "°C"
        forecasts = get_openmeteo_forecast(city['lat'], city['lon'], is_f)
        
        current = forecasts.get('current', 0)
        today_high = forecasts.get('day_0_high', 0)
        tmrw_high = forecasts.get('day_1_high', 0)
        day2_high = forecasts.get('day_2_high', 0)
        
        print(f"{city['name']:<15} {current:>8.1f}{unit} {today_high:>8.1f}{unit} "
              f"{tmrw_high:>8.1f}{unit} {day2_high:>8.1f}{unit}")
    except Exception as e:
        print(f"{city['name']:<15} Error: {e}")

print("\n" + "=" * 80)
print("WUNDERGROUND CURRENT TEMPS TO CHECK MANUALLY:")
print("  NYC:    https://www.wunderground.com/weather/us/ny/new-york-city")
print("  Dallas: https://www.wunderground.com/weather/us/tx/dallas")
print("  Atlanta:https://www.wunderground.com/weather/us/ga/atlanta")
print("  Toronto:https://www.wunderground.com/weather/ca/on/toronto")
print("  Seoul:  https://www.wunderground.com/weather/kr/seoul")
print("=" * 80)
