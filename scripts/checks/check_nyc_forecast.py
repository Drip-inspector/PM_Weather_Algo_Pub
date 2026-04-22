"""Check NYC Feb 14 forecast."""
import asyncio
from datetime import datetime, timezone
from src.core.config import get_config
from src.data import weather_api

async def main():
    config = get_config()
    cities = config.get_all_cities()
    nyc_config = cities.get('new_york')
    
    target_date = datetime(2026, 2, 14, tzinfo=timezone.utc)
    
    weights = config.get('weather.ensemble_weights', {'ecmwf': 0.5, 'gfs': 0.3, 'nws': 0.2})
    
    forecast = await weather_api.get_forecast(
        'new_york', nyc_config, target_date,
        weights, 1.5, 2.5
    )
    
    forecast_f = forecast.high_temp_c * 1.8 + 32
    
    print(f'NYC Feb 14 Forecast:')
    print(f'  High: {forecast.high_temp_c:.1f}C = {forecast_f:.1f}F')
    print(f'  Uncertainty: +/- {forecast.uncertainty_c:.2f}C = +/- {forecast.uncertainty_c * 1.8:.2f}F')
    print(f'  Source: {forecast.source}')
    print()
    print(f'Our NO positions (we win if bracket does NOT hit):')
    print(f'  42-43F bracket: effective risk zone [41.5, 43.5]F')
    print(f'  46-47F bracket: effective risk zone [45.5, 47.5]F')
    print()
    
    # Distance calculations
    dist_42_43 = min(abs(forecast_f - 41.5), abs(forecast_f - 43.5))
    dist_46_47 = min(abs(forecast_f - 45.5), abs(forecast_f - 47.5))
    
    status_42_43 = "AT RISK" if 41.5 <= forecast_f <= 43.5 else "SAFE"
    status_46_47 = "AT RISK" if 45.5 <= forecast_f <= 47.5 else "SAFE"
    
    print(f'Forecast {forecast_f:.1f}F analysis:')
    print(f'  vs 42-43F: {status_42_43} (distance: {dist_42_43:.1f}F from danger zone)')
    print(f'  vs 46-47F: {status_46_47} (distance: {dist_46_47:.1f}F from danger zone)')

asyncio.run(main())
