"""Check why Toronto stop-loss isn't triggering."""
from scipy import stats

# Toronto Feb 17
forecast = 5.3  # °C
sigma = 1.1     # °C
bracket_low = 4.5   # rounds to 5°C
bracket_high = 5.5  # rounds to 5°C

# P(bracket hits) = P(4.5 < X < 5.5)
p_high = stats.norm.cdf(bracket_high, loc=forecast, scale=sigma)
p_low = stats.norm.cdf(bracket_low, loc=forecast, scale=sigma)
prob = p_high - p_low

print(f"=== TORONTO FEB 17 STOP-LOSS CHECK ===")
print(f"Forecast: {forecast}°C ± {sigma}°C")
print(f"Bracket: 5°C (effective range: {bracket_low}-{bracket_high}°C)")
print(f"P(bracket hits) = {prob:.1%}")
print(f"Stop-loss threshold: 20%")
print(f"SHOULD TRIGGER: {'YES' if prob > 0.20 else 'NO'}")
print(f"\nThis is a {prob:.0%} chance we LOSE this position!")
