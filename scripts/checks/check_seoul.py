"""Check Seoul position and forecast."""
import asyncio
import sqlite3
from datetime import datetime, timezone
from scipy import stats

# Check Seoul position
conn = sqlite3.connect('data/live_trading.db')
c = conn.cursor()

c.execute('''
    SELECT bracket_title, direction, entry_price, quantity, timestamp
    FROM trades 
    WHERE status = 'open' AND bracket_title LIKE '%Seoul%'
''')

print('=== SEOUL POSITION ===')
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
    seoul_config = cities.get('seoul')
    
    weights = config.get('weather.ensemble_weights', {'ecmwf': 0.5, 'gfs': 0.3, 'nws': 0.2})
    
    # Feb 13 forecast
    target = datetime(2026, 2, 13, tzinfo=timezone.utc)
    forecast = await weather_api.get_forecast(
        'seoul', seoul_config, target,
        weights, 1.5, 2.5
    )
    
    print('=== CURRENT FORECAST (Feb 13) ===')
    print(f'High Temp: {forecast.high_temp_c:.1f}C ({forecast.high_temp_c * 9/5 + 32:.1f}F)')
    print(f'Uncertainty (sigma): +/-{forecast.uncertainty_c:.1f}C')
    print(f'Sources: {forecast.source}')
    
    # Calculate probability for 9C or higher
    sigma = forecast.uncertainty_c
    mean = forecast.high_temp_c
    
    # P(temp >= 9C)
    p_9_or_higher = 1 - stats.norm.cdf(9, loc=mean, scale=sigma)
    p_below_9 = stats.norm.cdf(9, loc=mean, scale=sigma)
    
    print()
    print('=== PROBABILITY ANALYSIS ===')
    print(f'P(temp >= 9C): {p_9_or_higher:.1%}')
    print(f'P(temp < 9C): {p_below_9:.1%}')
    
    print()
    print('=== RECOMMENDATION ===')
    print('We bet NO on "9C or higher"')
    print('We WIN if actual temp < 9C')
    print(f'Forecast: {mean:.1f}C +/- {sigma:.1f}C')
    print(f'Our win probability: {p_below_9*100:.1f}%')
    
    if p_below_9 > 0.75:
        print('\n>>> HOLD - Strong confidence (>75% win prob)')
    elif p_below_9 > 0.50:
        print('\n>>> HOLD - Good confidence (>50% win prob)')
    elif p_below_9 > 0.25:
        print('\n>>> CAUTION - Marginal (25-50% win prob)')
    else:
        print('\n>>> EXIT - Low confidence (<25% win prob)')

asyncio.run(get_forecast())
