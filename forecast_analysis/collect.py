"""
Multi-Model Forecast Analysis - Data Collection
Pulls 90 days of archived forecasts from multiple models and compares to actuals.
"""

import urllib.request
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import CITIES, MODELS, US_CITIES, VISUAL_CROSSING_KEY, DB_PATH, DAYS_TO_ANALYZE


def init_db():
    """Initialize database."""
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    
    conn.execute("""
        CREATE TABLE IF NOT EXISTS forecasts (
            id INTEGER PRIMARY KEY,
            model TEXT NOT NULL,
            city TEXT NOT NULL,
            target_date DATE NOT NULL,
            forecast_high_c REAL NOT NULL,
            collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(model, city, target_date)
        )
    """)
    
    conn.execute("""
        CREATE TABLE IF NOT EXISTS actuals (
            id INTEGER PRIMARY KEY,
            city TEXT NOT NULL,
            date DATE NOT NULL,
            actual_high_c REAL NOT NULL,
            source TEXT,
            collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(city, date)
        )
    """)
    
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_forecasts_model_city ON forecasts(model, city)
    """)
    
    conn.commit()
    return conn


def fetch_open_meteo_historical(lat: float, lon: float, start_date: str, end_date: str, model_params: dict) -> dict:
    """Fetch from Open-Meteo Historical Forecast API."""
    
    base_url = "https://historical-forecast-api.open-meteo.com/v1/forecast"
    
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
        "timezone": "UTC",
    }
    params.update(model_params.get("params", {}))
    
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"{base_url}?{query}"
    
    headers = {"User-Agent": "ForecastAnalysis/1.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
            daily = data.get("daily", {})
            dates = daily.get("time", [])
            temps = daily.get("temperature_2m_max", [])
            return {d: t for d, t in zip(dates, temps) if t is not None}
    except urllib.error.HTTPError as e:
        if e.code == 429:
            wait_time = 60  # Wait 60 seconds on rate limit
            print(f"    Rate limited, waiting {wait_time}s...")
            time.sleep(wait_time)
            return fetch_open_meteo_historical(lat, lon, start_date, end_date, model_params)
        print(f"    HTTP Error {e.code}: {e.reason}")
        return {}
    except Exception as e:
        print(f"    Error: {e}")
        return {}


def fetch_visual_crossing(lat: float, lon: float, start_date: str, end_date: str) -> dict:
    """Fetch from Visual Crossing API."""
    
    url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{lat},{lon}/{start_date}/{end_date}?unitGroup=metric&key={VISUAL_CROSSING_KEY}&include=days&elements=datetime,tempmax"
    
    headers = {"User-Agent": "ForecastAnalysis/1.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read())
            days = data.get("days", [])
            return {d["datetime"]: d.get("tempmax") for d in days if d.get("tempmax") is not None}
    except Exception as e:
        print(f"    Error: {e}")
        return {}


def copy_actuals_from_backtest_v2(conn):
    """Copy actuals from backtest_v2 database."""
    print("\nCopying actuals from backtest_v2...")
    
    backtest_db = "backtest_v2/accuracy_study.db"
    if not Path(backtest_db).exists():
        print("  backtest_v2 DB not found!")
        return 0
    
    bt_conn = sqlite3.connect(backtest_db)
    actuals = bt_conn.execute("SELECT city, date, actual_high_c, source FROM actuals").fetchall()
    bt_conn.close()
    
    count = 0
    for city, date, temp, source in actuals:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO actuals (city, date, actual_high_c, source) VALUES (?, ?, ?, ?)",
                (city, date, temp, source)
            )
            count += 1
        except:
            pass
    
    conn.commit()
    print(f"  Copied {count} actuals")
    return count


def collect_forecasts(conn):
    """Collect historical forecasts from all models."""
    
    end_date = datetime.now(timezone.utc) - timedelta(days=1)
    start_date = end_date - timedelta(days=DAYS_TO_ANALYZE)
    
    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")
    
    print(f"\nCollecting forecasts: {start_str} to {end_str}")
    print(f"Models: {len(MODELS)}")
    print(f"Cities: {len(CITIES)}")
    
    total_collected = 0
    
    models_done = 0
    total_models = len(MODELS)
    status_file = "forecast_analysis/status.json"
    
    for model_id, model_config in MODELS.items():
        print(f"\n{'='*60}")
        print(f"MODEL: {model_config['name']}")
        print(f"{'='*60}")
        
        write_status(status_file, f"Collecting {model_config['name']} ({models_done+1}/{total_models})")
        
        coverage = model_config.get("coverage", "global")
        
        for city_id, city_config in CITIES.items():
            # Check coverage
            if coverage == "us_only" and city_id not in US_CITIES:
                continue
            
            lat = city_config["lat"]
            lon = city_config["lon"]
            
            # Check existing count
            existing = conn.execute(
                "SELECT COUNT(*) FROM forecasts WHERE model=? AND city=?",
                (model_id, city_id)
            ).fetchone()[0]
            
            if existing >= DAYS_TO_ANALYZE - 5:  # Allow small gap
                print(f"  {city_id}: Already has {existing} days, skipping")
                continue
            
            print(f"  {city_id}: ", end="", flush=True)
            
            # Fetch data
            if model_id == "visual_crossing":
                data = fetch_visual_crossing(lat, lon, start_str, end_str)
            else:
                data = fetch_open_meteo_historical(lat, lon, start_str, end_str, model_config)
            
            # Store
            if data:
                for date_str, temp_c in data.items():
                    try:
                        conn.execute(
                            "INSERT OR IGNORE INTO forecasts (model, city, target_date, forecast_high_c) VALUES (?, ?, ?, ?)",
                            (model_id, city_id, date_str, temp_c)
                        )
                    except:
                        pass
                conn.commit()
                print(f"{len(data)} days")
                total_collected += len(data)
            else:
                print("FAILED")
            
            # Rate limit - Open-Meteo Historical API needs longer delays
            time.sleep(3)
    
        models_done += 1
    
    print(f"\nTotal forecasts collected: {total_collected}")
    write_status(status_file, f"Complete! {total_collected} forecasts collected across {models_done} models")
    return total_collected


def write_status(status_file, message):
    """Write status to file for monitoring."""
    import json
    from datetime import datetime, timezone
    
    status = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "message": message,
    }
    
    try:
        Path(status_file).parent.mkdir(parents=True, exist_ok=True)
        with open(status_file, "w") as f:
            json.dump(status, f)
    except:
        pass


def main():
    status_file = "forecast_analysis/status.json"
    
    print("="*60)
    print("MULTI-MODEL FORECAST ANALYSIS - DATA COLLECTION")
    print("="*60)
    
    write_status(status_file, "Starting collection...")
    
    conn = init_db()
    
    # Copy actuals
    copy_actuals_from_backtest_v2(conn)
    
    # Collect forecasts
    collect_forecasts(conn)
    
    # Summary
    print("\n" + "="*60)
    print("COLLECTION SUMMARY")
    print("="*60)
    
    forecast_count = conn.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0]
    actual_count = conn.execute("SELECT COUNT(*) FROM actuals").fetchone()[0]
    
    print(f"\nTotal forecasts: {forecast_count:,}")
    print(f"Total actuals: {actual_count:,}")
    
    print("\nBy model:")
    for row in conn.execute("SELECT model, COUNT(*) FROM forecasts GROUP BY model ORDER BY COUNT(*) DESC"):
        print(f"  {row[0]}: {row[1]:,}")
    
    conn.close()
    
    # Final status
    write_status("forecast_analysis/status.json", f"DONE - {forecast_count} forecasts, {actual_count} actuals")
    
    print("\nDone!")


if __name__ == "__main__":
    main()
