"""
Backfill forecast errors for ALL lead times (1d, 2d, 3d).
Uses Open-Meteo Historical Forecast API (GFS data from 2021+) and ERA5 actuals.
Properly resumes from where it left off.
"""
import sqlite3
import requests
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
import sys
import numpy as np

# City coordinates (same as cities.yaml)
CITIES = {
    "ankara": (40.1281, 32.9951),
    "atlanta": (33.6407, -84.4277),
    "buenos_aires": (-34.8222, -58.5358),
    "chicago": (41.9742, -87.9073),
    "dallas": (32.8998, -97.0403),
    "london": (51.5053, 0.0553),
    "los_angeles": (33.9425, -118.4081),
    "miami": (25.7959, -80.2870),
    "new_york": (40.7769, -73.8740),
    "seattle": (47.4502, -122.3088),
    "seoul": (37.4691, 126.4505),  # Incheon Airport
    "toronto": (43.6777, -79.6248),
    "wellington": (-41.3272, 174.8050),
}

TARGET_RECORDS_PER_CITY = 365  # ~1 year of data

def get_season(date, lat):
    """Get season from date, accounting for hemisphere."""
    month = date.month
    if lat < 0:  # Southern hemisphere
        if month in [12, 1, 2]: return 'summer'
        elif month in [3, 4, 5]: return 'fall'
        elif month in [6, 7, 8]: return 'winter'
        else: return 'spring'
    else:  # Northern hemisphere
        if month in [12, 1, 2]: return 'winter'
        elif month in [3, 4, 5]: return 'spring'
        elif month in [6, 7, 8]: return 'summer'
        else: return 'fall'

def fetch_historical_forecast(lat, lon, forecast_date, target_date):
    """Fetch historical forecast from Open-Meteo."""
    url = "https://historical-forecast-api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": forecast_date.strftime("%Y-%m-%d"),
        "end_date": target_date.strftime("%Y-%m-%d"),
        "daily": "temperature_2m_max",
        "timezone": "UTC",
    }
    
    try:
        r = requests.get(url, params=params, timeout=30)
        if r.status_code != 200:
            return None
        data = r.json()
        dates = data.get("daily", {}).get("time", [])
        temps = data.get("daily", {}).get("temperature_2m_max", [])
        
        target_str = target_date.strftime("%Y-%m-%d")
        for i, d in enumerate(dates):
            if d == target_str and i < len(temps):
                return temps[i]
        return None
    except:
        return None

def fetch_era5_actual(lat, lon, target_date):
    """Fetch actual temperature from ERA5 archive."""
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": target_date.strftime("%Y-%m-%d"),
        "end_date": target_date.strftime("%Y-%m-%d"),
        "daily": "temperature_2m_max",
        "timezone": "UTC",
    }
    
    try:
        r = requests.get(url, params=params, timeout=30)
        if r.status_code != 200:
            return None
        data = r.json()
        temps = data.get("daily", {}).get("temperature_2m_max", [])
        return temps[0] if temps else None
    except:
        return None

def get_existing_dates(conn, city, lead_days):
    """Get set of target dates already in database."""
    c = conn.cursor()
    c.execute("SELECT target_date FROM forecast_errors WHERE city=? AND lead_days=?", (city, lead_days))
    return {row[0] for row in c.fetchall()}

def main():
    db_path = Path("data/calibration/seasonal_calibration.db")
    conn = sqlite3.connect(db_path)
    
    # Date range
    end_date = datetime(2026, 2, 5)
    start_date = datetime(2025, 2, 5)
    
    total_records = 0
    
    for lead_days in [2, 3]:  # Skip 1d as it's complete
        print(f"\n{'='*60}", flush=True)
        print(f"COLLECTING LEAD_{lead_days}D DATA", flush=True)
        print(f"{'='*60}", flush=True)
        
        for city, (lat, lon) in CITIES.items():
            # Check existing records for this city/lead
            existing = get_existing_dates(conn, city, lead_days)
            existing_count = len(existing)
            
            if existing_count >= TARGET_RECORDS_PER_CITY:
                print(f"{city.upper()}: Already complete ({existing_count} records)", flush=True)
                continue
            
            print(f"\n{city.upper()} (lead={lead_days}d): {existing_count} existing, collecting more...", flush=True)
            city_records = 0
            errors_list = []
            
            current = start_date
            while current <= end_date:
                date_str = current.strftime("%Y-%m-%d")
                
                # Skip if already have this date
                if date_str in existing:
                    current += timedelta(days=1)
                    continue
                
                # Get actual temp
                actual = fetch_era5_actual(lat, lon, current)
                if actual is None:
                    current += timedelta(days=1)
                    continue
                
                # Forecast date = target - lead_days
                forecast_date = current - timedelta(days=lead_days)
                forecast = fetch_historical_forecast(lat, lon, forecast_date, current)
                if forecast is None:
                    current += timedelta(days=1)
                    continue
                
                error = forecast - actual
                errors_list.append(error)
                season = get_season(current, lat)
                
                c = conn.cursor()
                c.execute("""
                    INSERT INTO forecast_errors 
                    (city, target_date, lead_days, forecast_temp_c, actual_temp_c, error_c, season, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (city, date_str, lead_days, forecast, actual, error, season, 
                      datetime.now(timezone.utc).isoformat()))
                
                city_records += 1
                total_records += 1
                
                if city_records % 50 == 0:
                    conn.commit()
                    sys.stdout.write(f"\r  {existing_count + city_records} records...")
                    sys.stdout.flush()
                
                current += timedelta(days=1)
                time.sleep(0.02)
            
            conn.commit()
            total_city = existing_count + city_records
            if errors_list:
                sigma = np.std(errors_list)
                print(f"\r  {total_city} records total (new sigma={sigma:.2f})", flush=True)
            else:
                print(f"\r  {total_city} records total", flush=True)
    
    conn.close()
    print(f"\n{'='*60}", flush=True)
    print(f"TOTAL NEW RECORDS: {total_records}", flush=True)
    print(f"{'='*60}", flush=True)

if __name__ == "__main__":
    main()
