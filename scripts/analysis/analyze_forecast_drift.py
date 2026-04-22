"""Analyze how much forecasts drift over 48 hours."""
import sqlite3

conn = sqlite3.connect('backtest/backtest_results.db')
cur = conn.cursor()

print("=== FORECAST DRIFT ANALYSIS ===")
print("How much do forecasts change from 48h out to 24h out to resolution?")
print()

# Check if we have the data
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [t[0] for t in cur.fetchall()]
print(f"Available tables: {tables}")

# Try to analyze from forecast_observations or similar
if 'forecast_observations' in tables:
    cur.execute('SELECT * FROM forecast_observations LIMIT 5')
    cols = [d[0] for d in cur.description]
    print(f"Columns: {cols}")
    
# Simpler approach - look at our calibration sigma values
print()
print("=== CALIBRATED UNCERTAINTIES (sigma) ===")
print("These represent typical forecast error at 24-48h lead time:")
print()

sigmas = {
    'London': 0.56,
    'Seattle': 0.91,
    'Miami': 0.70,
    'NYC': 1.02,
    'Toronto': 1.13,
    'Chicago': 1.20,
    'Atlanta': 1.48,
    'Dallas': 1.46,
    'Seoul': 1.15,
}

print("City          | Sigma (C) | 2-sigma range | Interpretation")
print("-" * 70)
for city, sigma in sorted(sigmas.items(), key=lambda x: x[1]):
    range_2sigma = sigma * 2
    print(f"{city:12} | {sigma:.2f}     | +/- {range_2sigma:.1f}C   | 95% of forecasts within {range_2sigma:.1f}C")

print()
print("=== STRATEGY IMPLICATION ===")
print("If forecast is 5C with sigma=1.1C:")
print("  - 68% chance actual is within 3.9-6.1C")
print("  - 95% chance actual is within 2.8-7.2C")
print()
print("PROBLEM: Betting NO on 5C when forecast is 5.3C is RISKY!")
print("The bracket is within 1 sigma of forecast.")
print()
print("RECOMMENDATION: Only bet on brackets that are 2+ sigmas away from forecast")
print("  For Toronto (sigma=1.1C): Don't bet NO on brackets within 2.2C of forecast")
print("  If forecast is 5.3C, safe NO bets are: <=3C or >=8C")

conn.close()
