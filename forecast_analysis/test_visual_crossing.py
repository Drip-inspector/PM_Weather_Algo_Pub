"""
Visual Crossing Accuracy Test
Compares VC historical forecasts against our known actuals.
"""
import sqlite3
import json
import urllib.request
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
import time

import os

# API Key
VC_KEY = os.environ.get("VISUAL_CROSSING_API_KEY", "")

# City name mappings for VC API
CITY_NAMES = {
    'new_york': 'New York, NY',
    'chicago': 'Chicago, IL',
    'miami': 'Miami, FL',
    'dallas': 'Dallas, TX',
    'seattle': 'Seattle, WA',
    'los_angeles': 'Los Angeles, CA',
    'atlanta': 'Atlanta, GA',
    'toronto': 'Toronto, Canada',
    'london': 'London, UK',
    'seoul': 'Seoul, South Korea',
    'wellington': 'Wellington, New Zealand',
    'buenos_aires': 'Buenos Aires, Argentina',
    'ankara': 'Ankara, Turkey',
}


def get_vc_historical(city_name: str, date: str) -> float | None:
    """Fetch historical observation from Visual Crossing."""
    url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{urllib.parse.quote(city_name)}/{date}?unitGroup=metric&key={VC_KEY}&include=days"
    
    req = urllib.request.Request(url, headers={"User-Agent": "WeatherBot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            return data['days'][0]['tempmax']
    except Exception as e:
        return None


def load_actuals() -> dict:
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


def run_test(samples_per_city: int = 20):
    """Run Visual Crossing accuracy test."""
    
    actuals = load_actuals()
    print(f"Loaded actuals for {len(actuals)} cities")
    
    results = {'errors': [], 'cities': {}}
    
    # Test each city
    for city_key, city_name in CITY_NAMES.items():
        if city_key not in actuals:
            print(f"Skipping {city_key} - no actuals")
            continue
        
        dates = sorted(actuals[city_key].keys())
        # Use most recent dates (more likely to have good VC data)
        test_dates = dates[-samples_per_city:] if len(dates) > samples_per_city else dates
        
        city_errors = []
        print(f"\nTesting {city_key} ({len(test_dates)} dates)...")
        
        for date in test_dates:
            actual = actuals[city_key][date]
            
            vc_temp = get_vc_historical(city_name, date)
            if vc_temp is not None:
                error = vc_temp - actual
                city_errors.append(error)
                results['errors'].append(error)
            
            time.sleep(0.3)  # Rate limiting
        
        if city_errors:
            mae = sum(abs(e) for e in city_errors) / len(city_errors)
            bias = sum(city_errors) / len(city_errors)
            results['cities'][city_key] = {'mae': mae, 'bias': bias, 'n': len(city_errors)}
            print(f"  MAE: {mae:.2f}°C, Bias: {bias:+.2f}°C (n={len(city_errors)})")
    
    # Summary
    print("\n" + "=" * 60)
    print("VISUAL CROSSING SUMMARY")
    print("=" * 60)
    
    if results['errors']:
        overall_mae = sum(abs(e) for e in results['errors']) / len(results['errors'])
        overall_bias = sum(results['errors']) / len(results['errors'])
        print(f"\nOverall MAE: {overall_mae:.2f}°C (n={len(results['errors'])})")
        print(f"Overall Bias: {overall_bias:+.2f}°C")
        
        print("\nBy City (sorted by MAE):")
        sorted_cities = sorted(results['cities'].items(), key=lambda x: x[1]['mae'])
        for city, data in sorted_cities:
            status = "✓ tradeable" if data['mae'] < 1.0 else "✗ too high"
            print(f"  {city}: {data['mae']:.2f}°C ({status})")
    
    return results


if __name__ == '__main__':
    run_test()
