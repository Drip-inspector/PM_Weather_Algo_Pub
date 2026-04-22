"""
Multi-Model Forecast Analysis - Accuracy Analysis
Compares forecast errors across all models and cities.
"""

import sqlite3
from datetime import datetime
from pathlib import Path
import math

from config import CITIES, MODELS, DB_PATH


def compute_statistics(errors: list) -> dict:
    """Compute comprehensive error statistics."""
    if not errors:
        return {}
    
    n = len(errors)
    
    # Basic stats
    mean_error = sum(errors) / n  # Bias
    mae = sum(abs(e) for e in errors) / n
    rmse = math.sqrt(sum(e**2 for e in errors) / n)
    
    # Sorted for percentiles
    sorted_errors = sorted(errors)
    abs_sorted = sorted(abs(e) for e in errors)
    
    # Percentiles
    p50 = abs_sorted[n // 2]
    p90 = abs_sorted[int(n * 0.90)] if n >= 10 else abs_sorted[-1]
    p95 = abs_sorted[int(n * 0.95)] if n >= 20 else abs_sorted[-1]
    
    # Accuracy thresholds
    within_1c = sum(1 for e in errors if abs(e) <= 1.0) / n * 100
    within_2c = sum(1 for e in errors if abs(e) <= 2.0) / n * 100
    
    # Variance and std dev
    variance = sum((e - mean_error)**2 for e in errors) / n
    std_dev = math.sqrt(variance)
    
    # Skewness and kurtosis (excess)
    if std_dev > 0:
        skewness = sum((e - mean_error)**3 for e in errors) / (n * std_dev**3)
        kurtosis = sum((e - mean_error)**4 for e in errors) / (n * std_dev**4) - 3
    else:
        skewness = 0
        kurtosis = 0
    
    return {
        "n": n,
        "bias": mean_error,
        "mae": mae,
        "rmse": rmse,
        "std": std_dev,
        "p50": p50,
        "p90": p90,
        "p95": p95,
        "within_1c": within_1c,
        "within_2c": within_2c,
        "skewness": skewness,
        "kurtosis": kurtosis,
        "min_error": min(errors),
        "max_error": max(errors),
    }


def run_analysis():
    """Run comprehensive forecast analysis."""
    
    if not Path(DB_PATH).exists():
        print(f"Database not found: {DB_PATH}")
        print("Run collect.py first!")
        return
    
    conn = sqlite3.connect(DB_PATH)
    
    print("="*80)
    print("MULTI-MODEL FORECAST ACCURACY ANALYSIS")
    print(f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC")
    print("="*80)
    
    # Get date range
    dates = conn.execute("""
        SELECT MIN(target_date), MAX(target_date) FROM forecasts
    """).fetchone()
    print(f"\nDate range: {dates[0]} to {dates[1]}")
    
    # Count data
    forecast_count = conn.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0]
    actual_count = conn.execute("SELECT COUNT(*) FROM actuals").fetchone()[0]
    print(f"Forecasts: {forecast_count:,} | Actuals: {actual_count:,}")
    
    # =========================================================================
    # OVERALL MODEL COMPARISON
    # =========================================================================
    print("\n" + "="*80)
    print("1. OVERALL MODEL COMPARISON (All Cities Combined)")
    print("="*80)
    
    model_stats = {}
    
    for model_id in MODELS.keys():
        # Join forecasts with actuals
        rows = conn.execute("""
            SELECT f.forecast_high_c - a.actual_high_c as error
            FROM forecasts f
            JOIN actuals a ON f.city = a.city AND f.target_date = a.date
            WHERE f.model = ?
        """, (model_id,)).fetchall()
        
        errors = [r[0] for r in rows]
        
        if errors:
            stats = compute_statistics(errors)
            model_stats[model_id] = stats
    
    # Sort by MAE
    sorted_models = sorted(model_stats.items(), key=lambda x: x[1].get("mae", 999))
    
    print(f"\n{'Model':<25} {'N':>6} {'MAE':>7} {'Bias':>7} {'RMSE':>7} {'<1°C':>7} {'<2°C':>7} {'P95':>7}")
    print("-" * 80)
    
    for model_id, stats in sorted_models:
        model_name = MODELS.get(model_id, {}).get("name", model_id)[:24]
        tradeable = "✓" if stats["mae"] < 1.0 else ""
        print(f"{model_name:<25} {stats['n']:>6} {stats['mae']:>6.2f}° {stats['bias']:>+6.2f}° {stats['rmse']:>6.2f}° {stats['within_1c']:>6.0f}% {stats['within_2c']:>6.0f}% {stats['p95']:>6.2f}° {tradeable}")
    
    # =========================================================================
    # BEST MODEL PER CITY
    # =========================================================================
    print("\n" + "="*80)
    print("2. BEST MODEL PER CITY")
    print("="*80)
    
    city_best = {}
    
    for city_id, city_config in CITIES.items():
        city_name = city_config["name"]
        best_model = None
        best_mae = 999
        city_results = []
        
        for model_id in MODELS.keys():
            rows = conn.execute("""
                SELECT f.forecast_high_c - a.actual_high_c as error
                FROM forecasts f
                JOIN actuals a ON f.city = a.city AND f.target_date = a.date
                WHERE f.model = ? AND f.city = ?
            """, (model_id, city_id)).fetchall()
            
            errors = [r[0] for r in rows]
            
            if errors:
                stats = compute_statistics(errors)
                city_results.append((model_id, stats))
                
                if stats["mae"] < best_mae:
                    best_mae = stats["mae"]
                    best_model = model_id
        
        if best_model:
            city_best[city_id] = {
                "name": city_name,
                "best_model": best_model,
                "best_mae": best_mae,
                "all_results": city_results,
            }
    
    print(f"\n{'City':<15} {'Best Model':<25} {'MAE':>7} {'2nd Best':<20} {'MAE':>7} {'Status':<10}")
    print("-" * 90)
    
    for city_id, data in sorted(city_best.items(), key=lambda x: x[1]["best_mae"]):
        results_sorted = sorted(data["all_results"], key=lambda x: x[1]["mae"])
        
        best = results_sorted[0]
        second = results_sorted[1] if len(results_sorted) > 1 else (None, {"mae": 0})
        
        best_name = MODELS.get(best[0], {}).get("name", best[0])[:24]
        second_name = MODELS.get(second[0], {}).get("name", second[0])[:19] if second[0] else ""
        
        status = "TRADEABLE" if data["best_mae"] < 1.0 else "MARGINAL" if data["best_mae"] < 1.5 else "SKIP"
        
        print(f"{data['name']:<15} {best_name:<25} {best[1]['mae']:>6.2f}° {second_name:<20} {second[1]['mae']:>6.2f}° {status:<10}")
    
    # =========================================================================
    # DETAILED CITY BREAKDOWN
    # =========================================================================
    print("\n" + "="*80)
    print("3. DETAILED CITY BREAKDOWN")
    print("="*80)
    
    for city_id, city_config in sorted(CITIES.items()):
        city_name = city_config["name"]
        
        print(f"\n--- {city_name} ---")
        
        city_models = []
        for model_id in MODELS.keys():
            rows = conn.execute("""
                SELECT f.forecast_high_c - a.actual_high_c as error
                FROM forecasts f
                JOIN actuals a ON f.city = a.city AND f.target_date = a.date
                WHERE f.model = ? AND f.city = ?
            """, (model_id, city_id)).fetchall()
            
            if rows:
                errors = [r[0] for r in rows]
                stats = compute_statistics(errors)
                city_models.append((model_id, stats))
        
        if city_models:
            city_models.sort(key=lambda x: x[1]["mae"])
            
            print(f"  {'Model':<22} {'N':>5} {'MAE':>6} {'Bias':>6} {'<1°C':>6} {'<2°C':>6}")
            for model_id, stats in city_models[:5]:  # Top 5
                model_name = MODELS.get(model_id, {}).get("name", model_id)[:21]
                print(f"  {model_name:<22} {stats['n']:>5} {stats['mae']:>5.2f}° {stats['bias']:>+5.2f}° {stats['within_1c']:>5.0f}% {stats['within_2c']:>5.0f}%")
    
    # =========================================================================
    # RECOMMENDATIONS
    # =========================================================================
    print("\n" + "="*80)
    print("4. RECOMMENDATIONS")
    print("="*80)
    
    tradeable = []
    marginal = []
    skip = []
    
    for city_id, data in city_best.items():
        if data["best_mae"] < 1.0:
            tradeable.append((city_id, data))
        elif data["best_mae"] < 1.5:
            marginal.append((city_id, data))
        else:
            skip.append((city_id, data))
    
    print(f"\n✅ TRADEABLE (MAE < 1.0°C): {len(tradeable)} cities")
    for city_id, data in sorted(tradeable, key=lambda x: x[1]["best_mae"]):
        model_name = MODELS.get(data["best_model"], {}).get("name", data["best_model"])
        print(f"   {data['name']}: Use {model_name} (MAE={data['best_mae']:.2f}°C)")
    
    print(f"\n⚠️ MARGINAL (1.0-1.5°C): {len(marginal)} cities")
    for city_id, data in sorted(marginal, key=lambda x: x[1]["best_mae"]):
        model_name = MODELS.get(data["best_model"], {}).get("name", data["best_model"])
        print(f"   {data['name']}: Use {model_name} (MAE={data['best_mae']:.2f}°C) - trade cautiously")
    
    print(f"\n❌ SKIP (MAE > 1.5°C): {len(skip)} cities")
    for city_id, data in sorted(skip, key=lambda x: x[1]["best_mae"]):
        print(f"   {data['name']}: MAE={data['best_mae']:.2f}°C - too inaccurate")
    
    conn.close()


if __name__ == "__main__":
    run_analysis()
