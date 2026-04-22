"""
Analyze existing forecast error data from seasonal_calibration.db
This data was already collected and has 9,571 forecast vs actual comparisons.
"""

import sqlite3
import math
from pathlib import Path
from datetime import datetime


def compute_statistics(errors: list) -> dict:
    """Compute comprehensive error statistics."""
    if not errors:
        return {}
    
    n = len(errors)
    mean_error = sum(errors) / n
    mae = sum(abs(e) for e in errors) / n
    rmse = math.sqrt(sum(e**2 for e in errors) / n)
    
    sorted_abs = sorted(abs(e) for e in errors)
    within_1c = sum(1 for e in errors if abs(e) <= 1.0) / n * 100
    within_2c = sum(1 for e in errors if abs(e) <= 2.0) / n * 100
    
    p90 = sorted_abs[int(n * 0.90)] if n >= 10 else sorted_abs[-1]
    p95 = sorted_abs[int(n * 0.95)] if n >= 20 else sorted_abs[-1]
    
    return {
        "n": n,
        "bias": mean_error,
        "mae": mae,
        "rmse": rmse,
        "within_1c": within_1c,
        "within_2c": within_2c,
        "p90": p90,
        "p95": p95,
    }


def analyze_seasonal_data():
    """Analyze the existing seasonal_calibration.db data."""
    
    db_path = "data/calibration/seasonal_calibration.db"
    
    if not Path(db_path).exists():
        print(f"Database not found: {db_path}")
        return
    
    conn = sqlite3.connect(db_path)
    
    print("="*80)
    print("FORECAST ACCURACY ANALYSIS - EXISTING DATA")
    print(f"Source: seasonal_calibration.db")
    print(f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC")
    print("="*80)
    
    # Check what's in the database
    total = conn.execute("SELECT COUNT(*) FROM forecast_errors").fetchone()[0]
    print(f"\nTotal forecast error records: {total:,}")
    
    # Date range
    dates = conn.execute("SELECT MIN(target_date), MAX(target_date) FROM forecast_errors").fetchone()
    print(f"Date range: {dates[0]} to {dates[1]}")
    
    # Check columns
    cols = conn.execute("PRAGMA table_info(forecast_errors)").fetchall()
    col_names = [c[1] for c in cols]
    print(f"Columns: {col_names}")
    
    # Sample data
    sample = conn.execute("SELECT * FROM forecast_errors LIMIT 3").fetchall()
    print(f"\nSample records:")
    for s in sample:
        print(f"  {dict(zip(col_names, s))}")
    
    # =========================================================================
    # OVERALL ACCURACY BY CITY
    # =========================================================================
    print("\n" + "="*80)
    print("1. OVERALL ACCURACY BY CITY")
    print("="*80)
    
    city_stats = {}
    
    cities = conn.execute("SELECT DISTINCT city FROM forecast_errors ORDER BY city").fetchall()
    
    for (city,) in cities:
        rows = conn.execute("""
            SELECT error_c FROM forecast_errors WHERE city = ?
        """, (city,)).fetchall()
        
        errors = [r[0] for r in rows]
        stats = compute_statistics(errors)
        city_stats[city] = stats
    
    # Sort by MAE
    sorted_cities = sorted(city_stats.items(), key=lambda x: x[1].get("mae", 999))
    
    print(f"\n{'City':<15} {'N':>6} {'MAE':>7} {'Bias':>7} {'RMSE':>7} {'<1C':>7} {'<2C':>7} {'P95':>7} Status")
    print("-" * 85)
    
    for city, stats in sorted_cities:
        status = "TRADEABLE" if stats["mae"] < 1.0 else "MARGINAL" if stats["mae"] < 1.5 else "SKIP"
        emoji = "[OK]" if stats["mae"] < 1.0 else "[!!]" if stats["mae"] < 1.5 else "[XX]"
        print(f"{city:<15} {stats['n']:>6} {stats['mae']:>6.2f}C {stats['bias']:>+6.2f}C {stats['rmse']:>6.2f}C {stats['within_1c']:>6.0f}% {stats['within_2c']:>6.0f}% {stats['p95']:>6.2f}C {emoji} {status}")
    
    # =========================================================================
    # ACCURACY BY LEAD TIME
    # =========================================================================
    print("\n" + "="*80)
    print("2. ACCURACY BY LEAD TIME (Days)")
    print("="*80)
    
    lead_days = conn.execute("SELECT DISTINCT lead_days FROM forecast_errors ORDER BY lead_days").fetchall()
    
    print(f"\n{'Lead':>6} {'N':>7} {'MAE':>7} {'Bias':>7} {'<1C':>7} {'<2C':>7}")
    print("-" * 45)
    
    for (lead,) in lead_days:
        rows = conn.execute("""
            SELECT error_c FROM forecast_errors WHERE lead_days = ?
        """, (lead,)).fetchall()
        
        errors = [r[0] for r in rows]
        stats = compute_statistics(errors)
        
        print(f"{lead:>5}d {stats['n']:>7} {stats['mae']:>6.2f}C {stats['bias']:>+6.2f}C {stats['within_1c']:>6.0f}% {stats['within_2c']:>6.0f}%")
    
    # =========================================================================
    # ACCURACY BY SEASON
    # =========================================================================
    print("\n" + "="*80)
    print("3. ACCURACY BY SEASON")
    print("="*80)
    
    seasons = conn.execute("SELECT DISTINCT season FROM forecast_errors ORDER BY season").fetchall()
    
    print(f"\n{'Season':<10} {'N':>7} {'MAE':>7} {'Bias':>7} {'<1C':>7} {'<2C':>7}")
    print("-" * 50)
    
    for (season,) in seasons:
        rows = conn.execute("""
            SELECT error_c FROM forecast_errors WHERE season = ?
        """, (season,)).fetchall()
        
        errors = [r[0] for r in rows]
        stats = compute_statistics(errors)
        
        print(f"{season:<10} {stats['n']:>7} {stats['mae']:>6.2f}C {stats['bias']:>+6.2f}C {stats['within_1c']:>6.0f}% {stats['within_2c']:>6.0f}%")
    
    # =========================================================================
    # CITY + LEAD TIME MATRIX
    # =========================================================================
    print("\n" + "="*80)
    print("4. CITY x LEAD TIME MATRIX (MAE in Celsius)")
    print("="*80)
    
    leads = [r[0] for r in lead_days]
    
    # Header
    print(f"\n{'City':<12}", end="")
    for lead in leads:
        print(f" {lead}d".rjust(6), end="")
    print("   Best")
    print("-" * (12 + 6 * len(leads) + 8))
    
    for city, _ in sorted_cities:
        print(f"{city:<12}", end="")
        best_lead = None
        best_mae = 999
        
        for lead in leads:
            rows = conn.execute("""
                SELECT error_c FROM forecast_errors 
                WHERE city = ? AND lead_days = ?
            """, (city, lead)).fetchall()
            
            if rows:
                errors = [r[0] for r in rows]
                mae = sum(abs(e) for e in errors) / len(errors)
                
                if mae < best_mae:
                    best_mae = mae
                    best_lead = lead
                
                # Color coding
                if mae < 1.0:
                    print(f" {mae:>5.2f}", end="")
                elif mae < 1.5:
                    print(f" {mae:>5.2f}", end="")
                else:
                    print(f" {mae:>5.2f}", end="")
            else:
                print("    --", end="")
        
        print(f"   {best_lead}d={best_mae:.2f}")
    
    # =========================================================================
    # RECOMMENDATIONS
    # =========================================================================
    print("\n" + "="*80)
    print("5. TRADING RECOMMENDATIONS")
    print("="*80)
    
    tradeable = [(c, s) for c, s in sorted_cities if s["mae"] < 1.0]
    marginal = [(c, s) for c, s in sorted_cities if 1.0 <= s["mae"] < 1.5]
    skip = [(c, s) for c, s in sorted_cities if s["mae"] >= 1.5]
    
    print(f"\n[OK] TRADEABLE (MAE < 1.0C): {len(tradeable)} cities")
    for city, stats in tradeable:
        print(f"     {city}: MAE={stats['mae']:.2f}C, {stats['within_1c']:.0f}% within 1C")
    
    print(f"\n[!!] MARGINAL (1.0-1.5C): {len(marginal)} cities")
    for city, stats in marginal:
        print(f"     {city}: MAE={stats['mae']:.2f}C - trade with caution")
    
    print(f"\n[XX] SKIP (MAE > 1.5C): {len(skip)} cities")
    for city, stats in skip:
        print(f"     {city}: MAE={stats['mae']:.2f}C - forecast too inaccurate")
    
    # Check for specific bad combinations
    print("\n" + "-"*40)
    print("SPECIFIC WARNINGS:")
    
    for (city,) in cities:
        for (lead,) in lead_days:
            rows = conn.execute("""
                SELECT error_c FROM forecast_errors 
                WHERE city = ? AND lead_days = ?
            """, (city, lead)).fetchall()
            
            if rows:
                errors = [r[0] for r in rows]
                mae = sum(abs(e) for e in errors) / len(errors)
                if mae > 2.0:
                    print(f"  WARNING: {city} at {lead}d lead has MAE={mae:.2f}C - very unreliable!")
    
    conn.close()
    print("\n" + "="*80)


if __name__ == "__main__":
    analyze_seasonal_data()
