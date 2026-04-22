"""Generate calibration with both season AND lead-time dimensions."""
import sqlite3
import yaml
from collections import defaultdict
import numpy as np
from datetime import datetime

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
c = conn.cursor()

print("=" * 70)
print("GENERATING SEASON + LEAD-TIME CALIBRATION")
print("=" * 70)

# Get all errors grouped by city, season, lead_days
c.execute("""
    SELECT city, season, lead_days, error_c
    FROM forecast_errors
    ORDER BY city, season, lead_days
""")

# Group data
data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
for city, season, lead_days, error in c.fetchall():
    data[city][season][lead_days].append(error)

conn.close()

# Calculate sigma for each combination
calibration = {}
print("\nCalculating sigma values...")
print("-" * 70)

for city in sorted(data.keys()):
    calibration[city] = {}
    print(f"\n{city.upper()}:")
    
    for season in ['winter', 'spring', 'summer', 'fall']:
        if season not in data[city]:
            continue
            
        calibration[city][season] = {}
        season_row = f"  {season:8s}"
        
        for lead_days in sorted(data[city][season].keys()):
            errors = data[city][season][lead_days]
            if len(errors) < 5:  # Need minimum samples
                continue
                
            sigma = np.std(errors)
            n = len(errors)
            
            key = f"lead_{lead_days}d"
            calibration[city][season][key] = round(sigma, 2)
            season_row += f"  {lead_days}d: s={sigma:.2f} (n={n})"
        
        print(season_row)

# Write YAML file
output_file = 'config/calibration_full.yaml'
header = f"""# Full Calibration Data: Season + Lead Time
# Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
# Data range: 2025-02-05 to 2026-02-05 (365 days)
# Records: 4758
# Source: Open-Meteo Historical Forecast API (GFS) + ERA5 actuals
#
# Sigma (standard deviation of forecast errors) by city, season, and lead time
# Format: city.season.lead_Xd -> sigma in °C

"""

with open(output_file, 'w') as f:
    f.write(header)
    yaml.dump(calibration, f, default_flow_style=False, sort_keys=True)

print("\n" + "=" * 70)
print(f"Written to: {output_file}")
print("=" * 70)

# Show Seoul specifically for verification
print("\nSEOUL (for verification):")
if 'seoul' in calibration:
    for season, leads in calibration['seoul'].items():
        print(f"  {season}: {leads}")
