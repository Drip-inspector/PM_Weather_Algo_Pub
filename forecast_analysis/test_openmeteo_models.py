# -*- coding: utf-8 -*-
"""
Test remaining Open-Meteo models overnight
Runs with long delays to avoid rate limits
"""
import sqlite3
import json
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
import time
import sys

# Cities with coordinates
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

# Models to test
MODELS = ['gem_seamless', 'arpege_seamless', 'jma_seamless', 'ukmo_seamless']


def get_openmeteo_historical(lat, lon, target_date, model, lead_days=1):
    """Fetch historical forecast from Open-Meteo."""
    target = datetime.strptime(target_date, '%Y-%m-%d')
    issue_date = (target - timedelta(days=lead_days)).strftime('%Y-%m-%d')
    
    url = f"https://historical-forecast-api.open-meteo.com/v1/forecast"
    params = f"latitude={lat}&longitude={lon}&start_date={issue_date}&end_date={target_date}&daily=temperature_2m_max&timezone=auto&models={model}"
    
    req = urllib.request.Request(f"{url}?{params}", headers={"User-Agent": "WeatherBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
            dates = data['daily']['time']
            temps = data['daily']['temperature_2m_max']
            idx = dates.index(target_date)
            return temps[idx]
    except Exception as e:
        return None


def load_actuals():
    """Load actual temperatures from seasonal_calibration.db."""
    db_path = Path(__file__).parent.parent / 'data' / 'calibration' / 'seasonal_calibration.db'
    conn = sqlite3.connect(str(db_path))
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


def run_test(samples_per_city=15, delay_seconds=5):
    """Run Open-Meteo model tests with rate limiting."""
    
    print(f"Starting Open-Meteo model test at {datetime.utcnow().isoformat()}")
    print(f"Models: {MODELS}")
    print(f"Samples per city: {samples_per_city}")
    print(f"Delay between requests: {delay_seconds}s")
    print()
    sys.stdout.flush()
    
    actuals = load_actuals()
    print(f"Loaded actuals for {len(actuals)} cities")
    sys.stdout.flush()
    
    results = {model: {'errors': [], 'cities': {}} for model in MODELS}
    
    for model in MODELS:
        print(f"\n{'='*60}")
        print(f"Testing {model}")
        print('='*60)
        sys.stdout.flush()
        
        for city_key, coords in CITIES.items():
            if city_key not in actuals:
                continue
            
            dates = sorted(actuals[city_key].keys())
            test_dates = dates[-samples_per_city:] if len(dates) > samples_per_city else dates
            
            city_errors = []
            success = 0
            
            for date in test_dates:
                actual = actuals[city_key][date]
                forecast = get_openmeteo_historical(
                    coords['lat'], coords['lon'], date, model
                )
                
                if forecast is not None:
                    error = forecast - actual
                    city_errors.append(error)
                    results[model]['errors'].append(error)
                    success += 1
                
                time.sleep(delay_seconds)
            
            if city_errors:
                mae = sum(abs(e) for e in city_errors) / len(city_errors)
                results[model]['cities'][city_key] = mae
                print(f"  {city_key}: MAE={mae:.2f}C ({success}/{len(test_dates)} samples)")
            else:
                print(f"  {city_key}: No data (rate limited?)")
            sys.stdout.flush()
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    
    for model, data in results.items():
        if data['errors']:
            mae = sum(abs(e) for e in data['errors']) / len(data['errors'])
            print(f"\n{model}: Overall MAE = {mae:.2f}C (n={len(data['errors'])})")
            for city, city_mae in sorted(data['cities'].items(), key=lambda x: x[1]):
                print(f"  {city}: {city_mae:.2f}C")
        else:
            print(f"\n{model}: No data collected")
    
    print(f"\nCompleted at {datetime.utcnow().isoformat()}")
    sys.stdout.flush()
    
    # Save results
    results_path = Path(__file__).parent / 'openmeteo_results.json'
    with open(results_path, 'w') as f:
        json.dump({
            'timestamp': datetime.utcnow().isoformat(),
            'models': {model: {
                'overall_mae': sum(abs(e) for e in data['errors']) / len(data['errors']) if data['errors'] else None,
                'n_samples': len(data['errors']),
                'cities': data['cities']
            } for model, data in results.items()}
        }, f, indent=2)
    print(f"\nResults saved to {results_path}")


if __name__ == '__main__':
    run_test()
