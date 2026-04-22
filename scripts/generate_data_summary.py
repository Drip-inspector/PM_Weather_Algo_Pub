# -*- coding: utf-8 -*-
"""Generate comprehensive forecast data summary"""
import sqlite3
from pathlib import Path

def main():
    print("=" * 80)
    print("FORECAST DATA INVENTORY")
    print("=" * 80)
    
    # 1. Seasonal Calibration (Open-Meteo best_match)
    print("\n" + "=" * 80)
    print("1. OPEN-METEO 'BEST_MATCH' (seasonal_calibration.db)")
    print("=" * 80)
    
    db_path = Path('data/calibration/seasonal_calibration.db')
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    # Overall stats
    cursor.execute('SELECT COUNT(*), MIN(target_date), MAX(target_date) FROM forecast_errors')
    count, min_date, max_date = cursor.fetchone()
    print(f"\nTotal Records: {count}")
    print(f"Date Range: {min_date} to {max_date}")
    
    # By lead time
    print("\n### MAE by Lead Time (all cities)")
    cursor.execute('''
        SELECT lead_days, COUNT(*), AVG(ABS(error_c))
        FROM forecast_errors
        GROUP BY lead_days
        ORDER BY lead_days
    ''')
    print(f"{'Lead':>6} | {'Samples':>8} | {'MAE':>8}")
    print("-" * 30)
    for lead, n, mae in cursor.fetchall():
        print(f"{lead:>5}d | {n:>8} | {mae:>7.2f}C")
    
    # By city and lead time
    print("\n### MAE by City and Lead Time")
    cursor.execute('''
        SELECT city, lead_days, COUNT(*), AVG(ABS(error_c))
        FROM forecast_errors
        GROUP BY city, lead_days
        ORDER BY city, lead_days
    ''')
    
    results = {}
    for city, lead, n, mae in cursor.fetchall():
        if city not in results:
            results[city] = {}
        results[city][lead] = (n, mae)
    
    # Print table
    print(f"\n{'City':<15} | {'1-day MAE':>10} | {'2-day MAE':>10} | {'Samples':>8}")
    print("-" * 55)
    for city in sorted(results.keys()):
        d1 = results[city].get(1, (0, 0))
        d2 = results[city].get(2, (0, 0))
        total = d1[0] + d2[0]
        print(f"{city:<15} | {d1[1]:>9.2f}C | {d2[1]:>9.2f}C | {total:>8}")
    
    conn.close()
    
    # 2. Backtest Results (multiple sources)
    print("\n" + "=" * 80)
    print("2. BACKTEST RESULTS (backtest_results.db)")
    print("=" * 80)
    
    db_path = Path('backtest/backtest_results.db')
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    # Overall by source
    print("\n### Overall MAE by Source")
    cursor.execute('''
        SELECT f.source, COUNT(*), AVG(ABS(f.forecast_high_f - a.actual_high_f)) / 1.8 as mae_c
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        GROUP BY f.source
        ORDER BY mae_c
    ''')
    print(f"{'Source':<20} | {'Samples':>8} | {'MAE':>8}")
    print("-" * 45)
    for source, n, mae in cursor.fetchall():
        status = "VALID" if mae > 0.1 else "INVALID"
        print(f"{source:<20} | {n:>8} | {mae:>7.2f}C  [{status}]")
    
    # By source and city (excluding ECMWF garbage)
    print("\n### MAE by Source and City (excluding ECMWF)")
    cursor.execute('''
        SELECT f.source, f.city, COUNT(*), AVG(ABS(f.forecast_high_f - a.actual_high_f)) / 1.8 as mae_c
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        WHERE f.source != 'ecmwf_ifs'
        GROUP BY f.source, f.city
        ORDER BY f.source, mae_c
    ''')
    
    current_source = None
    for source, city, n, mae in cursor.fetchall():
        if source != current_source:
            print(f"\n  {source}:")
            current_source = source
        print(f"    {city:<15}: {mae:.2f}C (n={n})")
    
    conn.close()
    
    # 3. Visual Crossing Results (from test)
    print("\n" + "=" * 80)
    print("3. VISUAL CROSSING (tested 2026-02-15)")
    print("=" * 80)
    
    vc_results = {
        'london': 0.39,
        'buenos_aires': 0.96,
        'ankara': 0.99,
        'seattle': 1.07,
        'los_angeles': 1.16,
        'chicago': 1.43,
        'miami': 1.44,
        'toronto': 1.62,
        'wellington': 1.67,
        'atlanta': 1.69,
        'seoul': 1.81,
        'new_york': 1.88,
        'dallas': 1.98,
    }
    
    print(f"\n{'City':<15} | {'MAE':>8}")
    print("-" * 30)
    for city, mae in sorted(vc_results.items(), key=lambda x: x[1]):
        print(f"{city:<15} | {mae:>7.2f}C")
    
    overall = sum(vc_results.values()) / len(vc_results)
    print(f"\nOverall MAE: {overall:.2f}C (n=260, 20 samples/city)")
    
    # 4. Comparison table
    print("\n" + "=" * 80)
    print("4. PROVIDER COMPARISON (MAE in Celsius)")
    print("=" * 80)
    
    # Load Open-Meteo data
    db_path = Path('data/calibration/seasonal_calibration.db')
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute('''
        SELECT city, AVG(ABS(error_c))
        FROM forecast_errors
        WHERE lead_days = 1
        GROUP BY city
    ''')
    om_data = {city: mae for city, mae in cursor.fetchall()}
    conn.close()
    
    # Load GFS data
    db_path = Path('backtest/backtest_results.db')
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute('''
        SELECT f.city, AVG(ABS(f.forecast_high_f - a.actual_high_f)) / 1.8 as mae_c
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        WHERE f.source = 'gfs_seamless'
        GROUP BY f.city
    ''')
    gfs_data = {city: mae for city, mae in cursor.fetchall()}
    
    cursor.execute('''
        SELECT f.city, AVG(ABS(f.forecast_high_f - a.actual_high_f)) / 1.8 as mae_c
        FROM forecasts f
        JOIN actuals a ON f.city = a.city AND f.target_date = a.date
        WHERE f.source = 'icon_seamless'
        GROUP BY f.city
    ''')
    icon_data = {city: mae for city, mae in cursor.fetchall()}
    conn.close()
    
    all_cities = sorted(set(om_data.keys()) | set(gfs_data.keys()) | set(vc_results.keys()))
    
    print(f"\n{'City':<15} | {'Open-Meteo':>11} | {'GFS':>8} | {'ICON':>8} | {'VC':>8} | {'Best':>12}")
    print("-" * 80)
    
    for city in all_cities:
        om = om_data.get(city)
        gfs = gfs_data.get(city)
        icon = icon_data.get(city)
        vc = vc_results.get(city)
        
        values = [(om, 'OM'), (gfs, 'GFS'), (icon, 'ICON'), (vc, 'VC')]
        valid = [(v, n) for v, n in values if v is not None]
        best_val, best_name = min(valid, key=lambda x: x[0]) if valid else (None, '-')
        
        om_s = f"{om:.2f}C" if om else "-"
        gfs_s = f"{gfs:.2f}C" if gfs else "-"
        icon_s = f"{icon:.2f}C" if icon else "-"
        vc_s = f"{vc:.2f}C" if vc else "-"
        best_s = f"{best_name} {best_val:.2f}C" if best_val else "-"
        
        print(f"{city:<15} | {om_s:>11} | {gfs_s:>8} | {icon_s:>8} | {vc_s:>8} | {best_s:>12}")
    
    # 5. Untested providers
    print("\n" + "=" * 80)
    print("5. UNTESTED PROVIDERS (rate limited)")
    print("=" * 80)
    print("\nOpen-Meteo Historical Forecast API models:")
    print("  - gem_seamless (Canadian GEM)")
    print("  - arpege_seamless (French ARPEGE)")
    print("  - jma_seamless (Japanese JMA)")
    print("  - ukmo_seamless (UK Met Office)")
    print("\nStatus: HTTP 429 Too Many Requests")
    print("Action: Schedule overnight cron job")


if __name__ == '__main__':
    main()
