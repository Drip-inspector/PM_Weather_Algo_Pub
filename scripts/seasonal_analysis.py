"""Analyze forecast uncertainty by season.

Since we only have ~3 months of collected data, we'll need to:
1. Use historical weather APIs to get a full year of forecast accuracy data
2. Or use published ECMWF/GFS verification statistics

For now, let's analyze what we have and identify the gap.
"""
import sqlite3
from datetime import datetime
from collections import defaultdict
import math

def get_season(date_str):
    """Get season from date string (YYYY-MM-DD)."""
    month = int(date_str.split('-')[1])
    if month in [12, 1, 2]:
        return 'winter'
    elif month in [3, 4, 5]:
        return 'spring'
    elif month in [6, 7, 8]:
        return 'summer'
    else:
        return 'fall'

def analyze_by_season():
    conn = sqlite3.connect('data/calibration/calibration.db')
    c = conn.cursor()
    
    # Get all cities
    c.execute("SELECT DISTINCT city FROM forecasts")
    cities = [row[0] for row in c.fetchall()]
    
    print("=" * 70)
    print("SEASONAL UNCERTAINTY ANALYSIS")
    print("=" * 70)
    
    # Current data range
    c.execute("SELECT MIN(target_date), MAX(target_date) FROM forecasts")
    min_d, max_d = c.fetchone()
    print(f"\nCurrent data: {min_d} to {max_d}")
    
    # Count by season
    season_counts = defaultdict(int)
    c.execute("SELECT target_date FROM forecasts")
    for (date,) in c.fetchall():
        season_counts[get_season(date)] += 1
    
    print("\nData by season:")
    for s in ['winter', 'spring', 'summer', 'fall']:
        print(f"  {s}: {season_counts.get(s, 0)} forecasts")
    
    print("\n" + "=" * 70)
    print("FORECAST ERROR BY CITY/SEASON/LEAD TIME")
    print("=" * 70)
    
    # Calculate errors where we have actuals
    for city in cities:
        print(f"\n{city.upper()}:")
        
        # Get matched forecasts with actuals
        c.execute("""
            SELECT f.target_date, f.lead_days, f.forecast_temp_c, a.actual_temp_c
            FROM forecasts f
            JOIN actuals a ON f.city = a.city AND f.target_date = a.date
            WHERE f.city = ?
            ORDER BY f.target_date, f.lead_days
        """, (city,))
        
        rows = c.fetchall()
        
        if not rows:
            print("  No matched data")
            continue
        
        # Group by season and lead time
        errors = defaultdict(lambda: defaultdict(list))
        for target_date, lead_days, forecast, actual in rows:
            season = get_season(target_date)
            error = forecast - actual
            errors[season][lead_days].append(error)
        
        # Calculate RMSE and bias for each group
        for season in ['winter', 'spring', 'summer', 'fall']:
            if season not in errors:
                continue
            
            print(f"\n  {season.capitalize()}:")
            for lead in sorted(errors[season].keys()):
                errs = errors[season][lead]
                n = len(errs)
                if n < 5:  # Need enough samples
                    continue
                
                bias = sum(errs) / n
                rmse = math.sqrt(sum(e**2 for e in errs) / n)
                mae = sum(abs(e) for e in errs) / n
                
                # Sigma (std dev of errors) - this is what we use for calibration
                sigma = math.sqrt(sum((e - bias)**2 for e in errs) / n)
                
                print(f"    Lead {lead}d: n={n:3d}  RMSE={rmse:.2f}C  MAE={mae:.2f}C  Bias={bias:+.2f}C  Sigma={sigma:.2f}C")
    
    print("\n" + "=" * 70)
    print("SUMMARY: CAN WE USE SEASONAL CALIBRATION?")
    print("=" * 70)
    print("""
Current situation:
- We have ~3 months of data (Nov 2025 - Feb 2026)
- This covers ONLY winter in Northern Hemisphere cities
- We need a full year to properly calibrate seasonally

Options:
1. Use ECMWF/GFS published skill statistics (they publish seasonal breakdowns)
2. Wait until we have a full year of collected data
3. Use historical weather data APIs to backfill

Recommendation:
- For now, use the winter data we have (most conservative)
- Add seasonal multipliers based on published NWS/ECMWF verification reports
- Summer typically has LOWER forecast uncertainty than winter
- Tropical cities have less seasonal variation
""")
    
    conn.close()

if __name__ == "__main__":
    analyze_by_season()
