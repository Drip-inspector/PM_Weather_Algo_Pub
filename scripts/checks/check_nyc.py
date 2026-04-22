"""Check NYC Feb 14 position and forecast."""
import asyncio
import sqlite3
from datetime import datetime, timezone
from scipy import stats

# Check NYC position
conn = sqlite3.connect('data/live_trading.db')
c = conn.cursor()

c.execute('''
    SELECT bracket_title, direction, entry_price, quantity, timestamp
    FROM trades 
    WHERE status = 'open' AND bracket_title LIKE '%New York%' AND bracket_title LIKE '%14%'
''')

print('=== NYC FEB 14 POSITIONS ===')
positions = c.fetchall()
for row in positions:
    print(f'Bracket: {row[0]}')
    print(f'Direction: {row[1]}')
    print(f'Entry Price: ${row[2]:.4f}')
    print(f'Size: ${row[3]:.2f}')
    print(f'Opened: {row[4]}')
    print()

conn.close()

# Get current forecast
async def get_forecast():
    from src.data import weather_api
    from src.core.config import Config
    
    config = Config()
    cities = config.get_all_cities()
    nyc_config = cities.get('new_york')
    
    weights = config.get('weather.ensemble_weights', {'ecmwf': 0.5, 'gfs': 0.3, 'nws': 0.2})
    
    # Feb 14 forecast
    target = datetime(2026, 2, 14, tzinfo=timezone.utc)
    forecast = await weather_api.get_forecast(
        'new_york', nyc_config, target,
        weights, 1.5, 2.5
    )
    
    print('=== CURRENT FORECAST (Feb 14) ===')
    temp_f = forecast.high_temp_c * 9/5 + 32
    sigma_f = forecast.uncertainty_c * 9/5  # Convert sigma to F
    print(f'High Temp: {forecast.high_temp_c:.1f}C ({temp_f:.1f}F)')
    print(f'Uncertainty (sigma): +/-{forecast.uncertainty_c:.1f}C (+/-{sigma_f:.1f}F)')
    print(f'Sources: {forecast.source}')
    
    # Convert 42-43F to Celsius for calculation
    # 42F = 5.56C, 43F = 6.11C
    bracket_low_c = (42 - 32) * 5/9  # 5.56C
    bracket_high_c = (43 - 32) * 5/9  # 6.11C
    
    sigma = forecast.uncertainty_c
    mean = forecast.high_temp_c
    
    # P(42F <= temp <= 43F) = P(5.56C <= temp <= 6.11C)
    p_in_bracket = stats.norm.cdf(bracket_high_c, loc=mean, scale=sigma) - stats.norm.cdf(bracket_low_c, loc=mean, scale=sigma)
    p_outside_bracket = 1 - p_in_bracket
    
    print()
    print('=== PROBABILITY ANALYSIS ===')
    print(f'Bracket: 42-43F ({bracket_low_c:.2f}C to {bracket_high_c:.2f}C)')
    print(f'Forecast mean: {mean:.1f}C ({temp_f:.1f}F)')
    print(f'Distance from bracket center: {abs(mean - (bracket_low_c + bracket_high_c)/2):.1f}C')
    print()
    print(f'P(temp in 42-43F): {p_in_bracket:.1%}')
    print(f'P(temp outside 42-43F): {p_outside_bracket:.1%}')
    
    print()
    print('=== RECOMMENDATION ===')
    print('We bet NO on "42-43F"')
    print('We WIN if actual temp is NOT in 42-43F range')
    print(f'Our win probability: {p_outside_bracket*100:.1f}%')
    
    if p_outside_bracket > 0.75:
        print('\n>>> HOLD - Strong confidence (>75% win prob)')
    elif p_outside_bracket > 0.50:
        print('\n>>> HOLD - Good confidence (>50% win prob)')
    elif p_outside_bracket > 0.25:
        print('\n>>> CAUTION - Marginal (25-50% win prob)')
    else:
        print('\n>>> EXIT - Low confidence (<25% win prob)')

asyncio.run(get_forecast())
