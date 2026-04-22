#!/usr/bin/env python3
"""Analyze partial backtest results."""

import sqlite3
import statistics
from collections import defaultdict

conn = sqlite3.connect('backtest/backtest_results.db')
cursor = conn.cursor()

print("=" * 80)
print("PARTIAL BACKTEST ANALYSIS")
print("GFS forecasts vs ERA5 actuals (90-day test period)")
print("=" * 80)

# Check data availability
cursor.execute("SELECT COUNT(*) FROM actuals")
n_actuals = cursor.fetchone()[0]
cursor.execute("SELECT COUNT(*) FROM forecasts")
n_forecasts = cursor.fetchone()[0]

print(f"\nData collected:")
print(f"  Actuals: {n_actuals}")
print(f"  Forecasts: {n_forecasts}")

# Get forecast sources
cursor.execute("SELECT source, COUNT(*) FROM forecasts GROUP BY source")
sources = cursor.fetchall()
print(f"\nForecasts by source:")
for s, c in sources:
    print(f"  {s}: {c}")

if n_forecasts == 0 or n_actuals == 0:
    print("\nNot enough data for analysis yet.")
    conn.close()
    exit()

# Join forecasts with actuals and compute errors
cursor.execute("""
    SELECT f.city, f.lead_hours, f.source, f.forecast_high_f, a.actual_high_f,
           f.forecast_high_f - a.actual_high_f as error
    FROM forecasts f
    JOIN actuals a ON f.city = a.city AND f.target_date = a.date
    ORDER BY f.source, f.lead_hours, f.city
""")
rows = cursor.fetchall()

print(f"\nPaired records (forecast + actual): {len(rows)}")

# Aggregate by source and lead time
stats = defaultdict(lambda: defaultdict(lambda: {"errors": [], "abs_errors": []}))
city_stats = defaultdict(lambda: {"errors": [], "abs_errors": []})

for row in rows:
    city, lead_hours, source, forecast, actual, error = row
    abs_error = abs(error)
    
    stats[source][lead_hours]["errors"].append(error)
    stats[source][lead_hours]["abs_errors"].append(abs_error)
    
    city_stats[city]["errors"].append(error)
    city_stats[city]["abs_errors"].append(abs_error)

# Print summary by source and lead time
print("\n### ACCURACY BY SOURCE AND LEAD TIME")
print(f"{'Source':<20} {'Lead':>6} | {'N':>5} | {'MAE':>7} | {'Bias':>7} | {'<2F':>6} | {'<3F':>6}")
print("-" * 70)

for source in sorted(stats.keys()):
    for lead in sorted(stats[source].keys()):
        s = stats[source][lead]
        n = len(s["errors"])
        if n < 5:
            continue
        mae = statistics.mean(s["abs_errors"])
        bias = statistics.mean(s["errors"])
        within_2f = sum(1 for e in s["abs_errors"] if e <= 2) / n * 100
        within_3f = sum(1 for e in s["abs_errors"] if e <= 3) / n * 100
        
        # Convert lead hours to bucket label
        if lead <= 12:
            bucket = "0-12h"
        elif lead <= 24:
            bucket = "12-24h"
        elif lead <= 36:
            bucket = "24-36h"
        else:
            bucket = "36-48h"
        
        print(f"{source:<20} {bucket:>6} | {n:>5} | {mae:>6.2f}F | {bias:>+6.2f}F | {within_2f:>5.1f}% | {within_3f:>5.1f}%")

# City breakdown
print("\n### ACCURACY BY CITY (all sources combined)")
print(f"{'City':<15} | {'N':>5} | {'MAE':>7} | {'Bias':>7} | {'<2F':>6}")
print("-" * 55)

cities_sorted = sorted(city_stats.keys(), 
                      key=lambda c: statistics.mean(city_stats[c]["abs_errors"]))

for city in cities_sorted:
    s = city_stats[city]
    n = len(s["errors"])
    if n < 5:
        continue
    mae = statistics.mean(s["abs_errors"])
    bias = statistics.mean(s["errors"])
    within_2f = sum(1 for e in s["abs_errors"] if e <= 2) / n * 100
    
    print(f"{city:<15} | {n:>5} | {mae:>6.2f}F | {bias:>+6.2f}F | {within_2f:>5.1f}%")

conn.close()
