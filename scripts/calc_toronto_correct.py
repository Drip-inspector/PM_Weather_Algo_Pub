from scipy import stats

forecast = 5.3  # C
sigma = 1.13    # C

# CORRECT: Simple rounding for Celsius [4.5, 5.5)
bracket_low = 4.5
bracket_high = 5.5

p = stats.norm.cdf(bracket_high, forecast, sigma) - stats.norm.cdf(bracket_low, forecast, sigma)
print(f'Forecast: {forecast}C, Sigma: {sigma}C')
print(f'Bracket: 5C (rounds from {bracket_low}-{bracket_high}C)')
print(f'P(loss) = {p:.1%}')
print(f'SHOULD TRIGGER SL: YES' if p > 0.20 else 'SHOULD TRIGGER SL: NO')
print(f'Threshold: 20%')
