"""
Forecast Provider Analysis
Tests Visual Crossing and Open-Meteo model variants against actual observations.

Uses the existing actuals from seasonal_calibration.db for comparison.
"""
import sqlite3
import json
import urllib.request
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
import time

import os

# API Keys
VISUAL_CROSSING_KEY = os.environ.get("VISUAL_CROSSING_API_KEY", "")

# Cities with coordinates (for Open-Meteo)
CITIES = {
    'new_york': {'lat': 40.7128, 'lon': -74.0060},
    'chicago': {'lat': 41.8781, 'lon': -87.6298},
    'miami': {'lat': 25.7617, 'lon': -80.1918},
    'dallas': {'lat': 32.7767, 'lon': -96.7970},
    'seattle': {'lat': 47.6062, 'lon': -122.3321},
    'los_angeles': {'lat': 34.0522, 'lon': -118.2437},
    'atlanta': {'lat': 33.7490, 'lon': -84.3880},
    'toronto': {'lat': 43.6532, 'lon': -79.3832},
    'london': {'lat': 51.5074, 'lon': -0.1278},
    'seoul': {'lat': 37.5665, 'lon': 126.9780},
}

# Open-Meteo model options (via historical forecast API)
# These are the models we DON'T have data for yet
OPEN_METEO_MODELS = {
    'gem_seamless': 'gem_seamless',      # Canadian GEM
    'arpege_seamless': 'arpege_seamless', # French ARPEGE
    'jma_seamless': 'jma_seamless',       # Japanese JMA
    'ukmo_seamless': 'ukmo_seamless',     # UK Met Office
}


def get_visual_crossing_historical(city: str, date: str) -> float | None:
    """Fetch historical forecast from Visual Crossing (what they predicted on the day before)."""
    url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{urllib.parse.quote(city)}/{date}?unitGroup=metric&key={VISUAL_CROSSING_KEY}&include=days"
    
    req = urllib.request.Request(url, headers={"User-Agent": "WeatherBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            return data['days'][0]['tempmax']
    except Exception as e:
        print(f"  VC Error for {city} {date}: {e}")
        return None


def get_openmeteo_historical_forecast(city: str, lat: float, lon: float, 
                                       target_date: str, model: str, 
                                       lead_days: int = 1) -> float | None:
    """
    Fetch historical forecast from Open-Meteo.
    Uses the historical forecast API to get what the model predicted.
    
    target_date: The date we want the forecast FOR (YYYY-MM-DD)
    lead_days: How many days ahead the forecast was made
    """
    # Calculate forecast issue date
    target = datetime.strptime(target_date, '%Y-%m-%d')
    issue_date = (target - timedelta(days=lead_days)).strftime('%Y-%m-%d')
    
    # Open-Meteo historical forecast API
    url = f"https://historical-forecast-api.open-meteo.com/v1/forecast"
    params = {
        'latitude': lat,
        'longitude': lon,
        'start_date': issue_date,
        'end_date': target_date,
        'daily': 'temperature_2m_max',
        'timezone': 'auto',
        'models': model
    }
    
    query = '&'.join(f"{k}={v}" for k, v in params.items())
    full_url = f"{url}?{query}"
    
    req = urllib.request.Request(full_url, headers={"User-Agent": "WeatherBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            # Get the forecast for target_date
            dates = data['daily']['time']
            temps = data['daily']['temperature_2m_max']
            idx = dates.index(target_date)
            return temps[idx]
    except Exception as e:
        print(f"  OM {model} Error for {city} {target_date}: {e}")
        return None


def load_actuals(db_path: str) -> dict:
    """Load actual temperatures from seasonal_calibration.db."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT DISTINCT city, target_date, actual_temp_c 
        FROM forecast_errors
        WHERE lead_days = 1
    ''')
    
    actuals = {}
    for city, date, temp in cursor.fetchall():
        if city not in actuals:
            actuals[city] = {}
        actuals[city][date] = temp
    
    conn.close()
    return actuals


def run_analysis(sample_size: int = 30):
    """Run analysis on providers with sample of actuals."""
    
    # Load actuals
    db_path = Path(__file__).parent.parent / 'data' / 'calibration' / 'seasonal_calibration.db'
    actuals = load_actuals(str(db_path))
    
    print(f"Loaded actuals for {len(actuals)} cities")
    
    # Results storage
    results = {model: {'errors': [], 'cities': {}} for model in ['visual_crossing'] + list(OPEN_METEO_MODELS.keys())}
    
    # Sample dates from actuals (use recent dates that APIs support)
    test_dates = []
    for city in CITIES:
        if city in actuals:
            dates = sorted(actuals[city].keys())
            # Take most recent dates (more likely to have API data)
            recent = dates[-sample_size:] if len(dates) > sample_size else dates
            test_dates.extend([(city, d) for d in recent])
    
    print(f"Testing {len(test_dates)} city-date combinations")
    print()
    
    # Test each provider
    for i, (city, date) in enumerate(test_dates[:100]):  # Limit to 100 for initial test
        if city not in CITIES:
            continue
            
        actual = actuals.get(city, {}).get(date)
        if actual is None:
            continue
        
        coords = CITIES[city]
        
        # Visual Crossing
        vc_forecast = get_visual_crossing_historical(city.replace('_', ' ').title(), date)
        if vc_forecast is not None:
            error = vc_forecast - actual
            results['visual_crossing']['errors'].append(error)
            if city not in results['visual_crossing']['cities']:
                results['visual_crossing']['cities'][city] = []
            results['visual_crossing']['cities'][city].append(error)
        
        # Open-Meteo models
        for model_name, model_id in OPEN_METEO_MODELS.items():
            forecast = get_openmeteo_historical_forecast(
                city, coords['lat'], coords['lon'], date, model_id
            )
            if forecast is not None:
                error = forecast - actual
                results[model_name]['errors'].append(error)
                if city not in results[model_name]['cities']:
                    results[model_name]['cities'][city] = []
                results[model_name]['cities'][city].append(error)
        
        # Rate limiting
        time.sleep(0.5)  # Be nice to APIs
        
        if (i + 1) % 10 == 0:
            print(f"  Processed {i + 1}/{len(test_dates[:100])} samples")
    
    # Calculate and print results
    print()
    print("=" * 60)
    print("RESULTS")
    print("=" * 60)
    
    for model_name, data in results.items():
        if not data['errors']:
            print(f"\n{model_name}: No data")
            continue
            
        errors = data['errors']
        mae = sum(abs(e) for e in errors) / len(errors)
        bias = sum(errors) / len(errors)
        
        print(f"\n{model_name}:")
        print(f"  Overall MAE: {mae:.2f}°C (n={len(errors)})")
        print(f"  Bias: {bias:+.2f}°C")
        print(f"  By city:")
        for city, city_errors in sorted(data['cities'].items()):
            city_mae = sum(abs(e) for e in city_errors) / len(city_errors)
            print(f"    {city}: {city_mae:.2f}°C (n={len(city_errors)})")


if __name__ == '__main__':
    run_analysis()
