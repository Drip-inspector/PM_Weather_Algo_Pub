"""Backfill 365+ days of seasonal calibration using ERA5 + Historical Forecasts.

Data sources:
- Historical Forecast API: GFS forecasts from 2021-03-23 onwards
- Historical Weather API: ERA5 actuals for verification

This gives us seasonal calibration across all 4 seasons.
"""
import asyncio
import aiohttp
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
import sys
import math
from collections import defaultdict

# Force unbuffered output
import functools
print = functools.partial(print, flush=True)

# City coordinates
CITIES = {
    "ankara": (39.93, 32.86),
    "atlanta": (33.75, -84.39),
    "buenos_aires": (-34.60, -58.38),
    "chicago": (41.88, -87.63),
    "dallas": (32.78, -96.80),
    "london": (51.51, -0.13),
    "los_angeles": (34.05, -118.24),
    "miami": (25.76, -80.19),
    "new_york": (40.71, -74.01),
    "seattle": (47.61, -122.33),
    "seoul": (37.57, 126.98),
    "toronto": (43.65, -79.38),
    "wellington": (-41.29, 174.78),
}

DB_PATH = "data/calibration/seasonal_calibration.db"


def get_season(month: int, lat: float) -> str:
    """Get season from month, accounting for hemisphere."""
    if lat < 0:  # Southern hemisphere
        if month in [12, 1, 2]:
            return 'summer'
        elif month in [3, 4, 5]:
            return 'fall'
        elif month in [6, 7, 8]:
            return 'winter'
        else:
            return 'spring'
    else:  # Northern hemisphere
        if month in [12, 1, 2]:
            return 'winter'
        elif month in [3, 4, 5]:
            return 'spring'
        elif month in [6, 7, 8]:
            return 'summer'
        else:
            return 'fall'


def init_db():
    """Initialize the calibration database."""
    import os
    os.makedirs("data/calibration", exist_ok=True)
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Drop old table if exists to start fresh
    c.execute("DROP TABLE IF EXISTS forecast_errors")
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS forecast_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city TEXT NOT NULL,
            target_date TEXT NOT NULL,
            lead_days INTEGER NOT NULL,
            forecast_temp_c REAL NOT NULL,
            actual_temp_c REAL NOT NULL,
            error_c REAL NOT NULL,
            season TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            UNIQUE(city, target_date, lead_days)
        )
    """)
    
    conn.commit()
    return conn


async def fetch_historical_forecast(
    session: aiohttp.ClientSession,
    lat: float, lon: float,
    start_date: str,
    end_date: str,
) -> Dict[str, float]:
    """Fetch historical GFS forecasts (daily max temperature).
    
    Returns dict of date -> forecast_max_temp
    """
    url = "https://historical-forecast-api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "timezone": "UTC",
        "models": "gfs_seamless",  # GFS has longest history
    }
    
    try:
        async with session.get(url, params=params, timeout=60) as resp:
            if resp.status != 200:
                return {}
            data = await resp.json()
            daily = data.get("daily", {})
            times = daily.get("time", [])
            temps = daily.get("temperature_2m_max", [])
            
            result = {}
            for i, date in enumerate(times):
                if i < len(temps) and temps[i] is not None:
                    result[date] = temps[i]
            return result
    except Exception as e:
        print(f"    Error fetching forecast: {e}")
        return {}


async def fetch_era5_actuals(
    session: aiohttp.ClientSession,
    lat: float, lon: float,
    start_date: str,
    end_date: str,
) -> Dict[str, float]:
    """Fetch ERA5 actual temperatures (daily max).
    
    Returns dict of date -> actual_max_temp
    """
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "timezone": "UTC",
    }
    
    try:
        async with session.get(url, params=params, timeout=60) as resp:
            if resp.status != 200:
                return {}
            data = await resp.json()
            daily = data.get("daily", {})
            times = daily.get("time", [])
            temps = daily.get("temperature_2m_max", [])
            
            result = {}
            for i, date in enumerate(times):
                if i < len(temps) and temps[i] is not None:
                    result[date] = temps[i]
            return result
    except Exception as e:
        print(f"    Error fetching ERA5: {e}")
        return {}


async def backfill_city(
    session: aiohttp.ClientSession,
    city: str,
    lat: float, lon: float,
    conn: sqlite3.Connection,
    start_date: datetime,
    end_date: datetime,
):
    """Backfill one year of data for a city."""
    c = conn.cursor()
    
    # Fetch in chunks (API may have limits)
    chunk_days = 90
    current = start_date
    total_records = 0
    
    while current < end_date:
        chunk_end = min(current + timedelta(days=chunk_days), end_date)
        
        start_str = current.strftime("%Y-%m-%d")
        end_str = chunk_end.strftime("%Y-%m-%d")
        
        print(f"    Fetching {start_str} to {end_str}...")
        
        # Fetch forecasts and actuals
        forecasts = await fetch_historical_forecast(session, lat, lon, start_str, end_str)
        await asyncio.sleep(0.3)  # Rate limit
        actuals = await fetch_era5_actuals(session, lat, lon, start_str, end_str)
        await asyncio.sleep(0.3)
        
        # Match and compute errors
        for date_str, actual in actuals.items():
            # The historical forecast API returns what was predicted
            # We treat this as a ~1 day lead forecast (since it's the 0-24h forecast)
            if date_str in forecasts:
                forecast = forecasts[date_str]
                error = forecast - actual
                
                date = datetime.strptime(date_str, "%Y-%m-%d")
                season = get_season(date.month, lat)
                
                # Store as lead_days=1 (this is the day-of forecast)
                try:
                    c.execute("""
                        INSERT OR REPLACE INTO forecast_errors
                        (city, target_date, lead_days, forecast_temp_c, actual_temp_c,
                         error_c, season, fetched_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        city, date_str, 1,
                        forecast, actual, error,
                        season, datetime.now(timezone.utc).isoformat()
                    ))
                    total_records += 1
                except sqlite3.IntegrityError:
                    pass
        
        conn.commit()
        current = chunk_end + timedelta(days=1)
    
    return total_records


async def backfill_all_cities(days: int = 365):
    """Backfill forecast errors for all cities using ERA5 + Historical Forecasts."""
    print(f"Backfilling {days} days of seasonal calibration data...")
    print(f"Using: Historical Forecast API (GFS) + Historical Weather API (ERA5)")
    print(f"Database: {DB_PATH}")
    print()
    
    conn = init_db()
    
    # Date range: go back `days` days from a week ago (data lag)
    end_date = datetime.now(timezone.utc) - timedelta(days=7)
    start_date = end_date - timedelta(days=days)
    
    print(f"Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    print()
    
    total_records = 0
    
    async with aiohttp.ClientSession() as session:
        for city, (lat, lon) in CITIES.items():
            print(f"Processing {city}...")
            
            records = await backfill_city(
                session, city, lat, lon, conn,
                start_date, end_date
            )
            
            total_records += records
            print(f"  {city}: {records} records")
            print()
    
    conn.close()
    print(f"\nBackfill complete! Total: {total_records} records")
    print(f"\nRun 'python backfill_era5_seasonal.py analyze' to see results")


def analyze_seasonal():
    """Analyze seasonal uncertainty from backfilled data."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    print("=" * 70)
    print("SEASONAL UNCERTAINTY ANALYSIS (ERA5 + Historical Forecasts)")
    print("=" * 70)
    
    # Get date range
    c.execute("SELECT MIN(target_date), MAX(target_date), COUNT(*) FROM forecast_errors")
    min_d, max_d, count = c.fetchone()
    print(f"\nData range: {min_d} to {max_d} ({count} records)")
    
    # Count by season
    c.execute("SELECT season, COUNT(*) FROM forecast_errors GROUP BY season ORDER BY season")
    print("\nRecords by season:")
    season_counts = {}
    for season, cnt in c.fetchall():
        season_counts[season] = cnt
        print(f"  {season}: {cnt}")
    
    # Analyze by city, season
    results = {}
    
    c.execute("SELECT DISTINCT city FROM forecast_errors ORDER BY city")
    cities = [row[0] for row in c.fetchall()]
    
    print("\n" + "=" * 70)
    print("FORECAST ERROR BY CITY/SEASON (Lead 1d)")
    print("=" * 70)
    
    for city in cities:
        results[city] = {}
        print(f"\n{city.upper()}:")
        
        for season in ['winter', 'spring', 'summer', 'fall']:
            c.execute("""
                SELECT error_c FROM forecast_errors
                WHERE city = ? AND season = ?
            """, (city, season))
            
            rows = c.fetchall()
            if not rows or len(rows) < 10:
                continue
            
            errors = [r[0] for r in rows]
            n = len(errors)
            bias = sum(errors) / n
            rmse = math.sqrt(sum(e**2 for e in errors) / n)
            sigma = math.sqrt(sum((e - bias)**2 for e in errors) / n)
            
            results[city][season] = {
                "n": n, "bias": bias, "rmse": rmse, "sigma": sigma
            }
            print(f"  {season.capitalize():8} n={n:3d}  RMSE={rmse:.2f}C  Sigma={sigma:.2f}C  Bias={bias:+.2f}C")
    
    # Seasonal comparison
    print("\n" + "=" * 70)
    print("SEASONAL COMPARISON: Winter vs Summer (Lead 1d)")
    print("=" * 70)
    print(f"\n{'City':<15} | {'Winter':<10} | {'Summer':<10} | {'Diff':<10} | {'% Diff':<10}")
    print("-" * 60)
    
    seasonal_diffs = []
    for city in sorted(results.keys()):
        winter_sigma = results[city].get('winter', {}).get('sigma')
        summer_sigma = results[city].get('summer', {}).get('sigma')
        
        if winter_sigma and summer_sigma:
            diff = winter_sigma - summer_sigma
            pct = (diff / summer_sigma) * 100
            seasonal_diffs.append(pct)
            print(f"{city:<15} | {winter_sigma:>8.2f}C | {summer_sigma:>8.2f}C | {diff:>+8.2f}C | {pct:>+8.0f}%")
        elif winter_sigma:
            print(f"{city:<15} | {winter_sigma:>8.2f}C | {'N/A':>10} | {'N/A':>10} | {'N/A':>10}")
        elif summer_sigma:
            print(f"{city:<15} | {'N/A':>10} | {summer_sigma:>8.2f}C | {'N/A':>10} | {'N/A':>10}")
    
    if seasonal_diffs:
        avg_diff = sum(seasonal_diffs) / len(seasonal_diffs)
        print(f"\nAverage winter vs summer difference: {avg_diff:+.0f}%")
        if abs(avg_diff) > 15:
            print("CONCLUSION: Seasonal calibration IS NEEDED (>15% difference)")
        else:
            print("CONCLUSION: Seasonal difference is NEGLIGIBLE (<15%)")
    
    # Generate calibration YAML
    print("\n" + "=" * 70)
    print("GENERATING: config/calibration_seasonal.yaml")
    print("=" * 70)
    
    yaml_content = f"""# Seasonal Calibration Data
# Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}
# Data range: {min_d} to {max_d}
# Records: {count}
# Source: Open-Meteo Historical Forecast API (GFS) + ERA5 actuals
#
# Sigma (standard deviation of forecast errors) by city and season
# Lead time: 1 day (use these for day-ahead forecasts)

"""
    
    for city in sorted(results.keys()):
        yaml_content += f"{city}:\n"
        for season in ['winter', 'spring', 'summer', 'fall']:
            if season in results[city]:
                sigma = results[city][season]["sigma"]
                yaml_content += f"  {season}: {sigma:.2f}\n"
            else:
                yaml_content += f"  {season}: null  # No data\n"
        yaml_content += "\n"
    
    # Write YAML file
    with open("config/calibration_seasonal.yaml", "w") as f:
        f.write(yaml_content)
    
    print("\nWritten to: config/calibration_seasonal.yaml")
    
    conn.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "analyze":
        analyze_seasonal()
    else:
        asyncio.run(backfill_all_cities(365))
