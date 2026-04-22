"""Backfill seasonal calibration data using Open-Meteo Previous Runs API.

Uses hourly data with _previous_dayN suffix to get historical forecasts,
then computes daily max temperatures and forecast errors.
"""
import asyncio
import aiohttp
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List
import sys
import math
from collections import defaultdict

# City coordinates (same as cities.yaml)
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
    # Southern hemisphere has reversed seasons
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


async def fetch_forecast_comparison(
    session: aiohttp.ClientSession,
    city: str,
    lat: float, lon: float,
    past_days: int = 90,
) -> List[Dict]:
    """Fetch historical forecasts using hourly data and compute daily max.
    
    Uses Open-Meteo Previous Runs API with hourly temperature and _previous_dayN suffix.
    
    Returns list of {target_date, lead_days, forecast, actual, error, season}
    """
    results = []
    
    url = "https://previous-runs-api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m,temperature_2m_previous_day1,temperature_2m_previous_day2,temperature_2m_previous_day3",
        "timezone": "UTC",
        "past_days": past_days,
        "forecast_days": 3,
    }
    
    try:
        async with session.get(url, params=params, timeout=60) as resp:
            if resp.status != 200:
                text = await resp.text()
                print(f"  API error for {city}: {resp.status} - {text[:200]}")
                return []
            
            data = await resp.json()
            hourly = data.get("hourly", {})
            
            times = hourly.get("time", [])
            temp_current = hourly.get("temperature_2m", [])
            temp_day1 = hourly.get("temperature_2m_previous_day1", [])
            temp_day2 = hourly.get("temperature_2m_previous_day2", [])
            temp_day3 = hourly.get("temperature_2m_previous_day3", [])
            
            # Group by date and compute daily max
            daily_data = defaultdict(lambda: {"current": [], "day1": [], "day2": [], "day3": []})
            
            for i, time_str in enumerate(times):
                date = time_str[:10]  # YYYY-MM-DD
                
                if i < len(temp_current) and temp_current[i] is not None:
                    daily_data[date]["current"].append(temp_current[i])
                if i < len(temp_day1) and temp_day1[i] is not None:
                    daily_data[date]["day1"].append(temp_day1[i])
                if i < len(temp_day2) and temp_day2[i] is not None:
                    daily_data[date]["day2"].append(temp_day2[i])
                if i < len(temp_day3) and temp_day3[i] is not None:
                    daily_data[date]["day3"].append(temp_day3[i])
            
            # Compute daily max and errors
            for date_str, data in daily_data.items():
                if not data["current"]:
                    continue
                
                actual_max = max(data["current"])
                date = datetime.strptime(date_str, "%Y-%m-%d")
                month = date.month
                season = get_season(month, lat)
                
                # Lead 1 day
                if data["day1"]:
                    fcst_max = max(data["day1"])
                    results.append({
                        "target_date": date_str,
                        "lead_days": 1,
                        "forecast": fcst_max,
                        "actual": actual_max,
                        "error": fcst_max - actual_max,
                        "season": season,
                    })
                
                # Lead 2 days
                if data["day2"]:
                    fcst_max = max(data["day2"])
                    results.append({
                        "target_date": date_str,
                        "lead_days": 2,
                        "forecast": fcst_max,
                        "actual": actual_max,
                        "error": fcst_max - actual_max,
                        "season": season,
                    })
                
                # Lead 3 days
                if data["day3"]:
                    fcst_max = max(data["day3"])
                    results.append({
                        "target_date": date_str,
                        "lead_days": 3,
                        "forecast": fcst_max,
                        "actual": actual_max,
                        "error": fcst_max - actual_max,
                        "season": season,
                    })
            
            return results
            
    except Exception as e:
        print(f"  Error fetching {city}: {e}")
        import traceback
        traceback.print_exc()
        return []


async def backfill_all_cities(days: int = 92):
    """Backfill forecast errors for all cities.
    
    Note: Open-Meteo Previous Runs API has a limit of ~92 past_days.
    For more data, we'd need multiple requests or use their paid tier.
    """
    print(f"Backfilling ~{days} days of seasonal calibration data...")
    print(f"Database: {DB_PATH}")
    print()
    
    conn = init_db()
    c = conn.cursor()
    
    total_records = 0
    
    async with aiohttp.ClientSession() as session:
        for city, (lat, lon) in CITIES.items():
            print(f"Processing {city}...")
            
            results = await fetch_forecast_comparison(
                session, city, lat, lon,
                past_days=min(days, 92)
            )
            
            # Store results
            for r in results:
                try:
                    c.execute("""
                        INSERT OR REPLACE INTO forecast_errors
                        (city, target_date, lead_days, forecast_temp_c, actual_temp_c, 
                         error_c, season, fetched_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        city, r["target_date"], r["lead_days"],
                        r["forecast"], r["actual"], r["error"],
                        r["season"], datetime.now(timezone.utc).isoformat()
                    ))
                except sqlite3.IntegrityError:
                    pass
            
            conn.commit()
            total_records += len(results)
            print(f"  {city}: {len(results)} records")
            
            await asyncio.sleep(0.5)
    
    conn.close()
    print(f"\nBackfill complete! Total: {total_records} records")
    print(f"\nRun 'python backfill_seasonal_data.py analyze' to see results")


def analyze_seasonal():
    """Analyze seasonal uncertainty from backfilled data."""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    print("=" * 70)
    print("SEASONAL UNCERTAINTY ANALYSIS")
    print("=" * 70)
    
    # Get date range
    c.execute("SELECT MIN(target_date), MAX(target_date), COUNT(*) FROM forecast_errors")
    min_d, max_d, count = c.fetchone()
    print(f"\nData range: {min_d} to {max_d} ({count} records)")
    
    # Count by season
    c.execute("SELECT season, COUNT(*) FROM forecast_errors GROUP BY season ORDER BY season")
    print("\nRecords by season:")
    for season, cnt in c.fetchall():
        print(f"  {season}: {cnt}")
    
    # Analyze by city, season, lead time
    results = {}
    
    c.execute("SELECT DISTINCT city FROM forecast_errors ORDER BY city")
    cities = [row[0] for row in c.fetchall()]
    
    print("\n" + "=" * 70)
    print("FORECAST ERROR BY CITY/SEASON/LEAD TIME")
    print("=" * 70)
    
    for city in cities:
        results[city] = {}
        print(f"\n{city.upper()}:")
        
        for season in ['winter', 'spring', 'summer', 'fall']:
            c.execute("""
                SELECT lead_days, error_c FROM forecast_errors
                WHERE city = ? AND season = ?
            """, (city, season))
            
            rows = c.fetchall()
            if not rows:
                continue
            
            errors_by_lead = defaultdict(list)
            for lead, error in rows:
                errors_by_lead[lead].append(error)
            
            if not errors_by_lead:
                continue
                
            results[city][season] = {}
            print(f"  {season.capitalize()}:")
            
            for lead in [1, 2, 3]:
                if lead not in errors_by_lead:
                    continue
                errs = errors_by_lead[lead]
                n = len(errs)
                if n < 5:
                    continue
                
                bias = sum(errs) / n
                rmse = math.sqrt(sum(e**2 for e in errs) / n)
                sigma = math.sqrt(sum((e - bias)**2 for e in errs) / n)
                
                results[city][season][lead] = {
                    "n": n, "bias": bias, "rmse": rmse, "sigma": sigma
                }
                print(f"    Lead {lead}d: n={n:3d}  RMSE={rmse:.2f}C  Sigma={sigma:.2f}C  Bias={bias:+.2f}C")
    
    # Seasonal comparison
    print("\n" + "=" * 70)
    print("SEASONAL COMPARISON (Winter vs Summer, Lead 1d)")
    print("=" * 70)
    print(f"\n{'City':<15} | {'Winter':<10} | {'Summer':<10} | {'Diff':<10} | {'% Diff':<10}")
    print("-" * 60)
    
    seasonal_diffs = []
    for city in sorted(results.keys()):
        winter_sigma = results[city].get('winter', {}).get(1, {}).get('sigma')
        summer_sigma = results[city].get('summer', {}).get(1, {}).get('sigma')
        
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
        print(f"\nAverage seasonal difference: {avg_diff:+.0f}%")
        if abs(avg_diff) > 15:
            print("CONCLUSION: Seasonal calibration IS needed (>15% difference)")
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
#
# Sigma (standard deviation of forecast errors) by city, season, lead time
# These values should be used in probability calculations

"""
    
    for city in sorted(results.keys()):
        yaml_content += f"{city}:\n"
        for season in ['winter', 'spring', 'summer', 'fall']:
            if season not in results[city] or not results[city][season]:
                yaml_content += f"  {season}: null  # No data\n"
                continue
            yaml_content += f"  {season}:\n"
            for lead in [1, 2, 3]:
                if lead in results[city][season]:
                    sigma = results[city][season][lead]["sigma"]
                    yaml_content += f"    {lead}d: {sigma:.2f}\n"
                else:
                    yaml_content += f"    {lead}d: null\n"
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
        asyncio.run(backfill_all_cities(92))
