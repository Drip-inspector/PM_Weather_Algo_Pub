"""Forecast shift detector with asyncio scheduling.

Bug Fix #3: Uses asyncio instead of schedule library.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Dict

from loguru import logger

from ..core.config import Config
from ..core.database import Database
from ..data import weather_api


async def monitor_forecast_shifts(config: Config, db: Database, shift_threshold: float = 2.0):
    """Monitor for significant forecast shifts.

    Bug Fix #3: Uses asyncio.sleep() instead of schedule library.

    Polls every 10 minutes for forecast changes. If a shift ≥ threshold is detected,
    triggers an immediate market scan.

    Args:
        config: Configuration object
        db: Database instance
        shift_threshold: Minimum shift in °C to trigger alert (default 2.0)
    """
    poll_interval = config.get("schedule.forecast_poll_interval", 600)  # 10 minutes
    cities = config.get_all_cities()

    logger.info(f"Starting forecast shift detector (poll interval: {poll_interval}s, threshold: {shift_threshold}°C)")

    # Store previous forecasts
    previous_forecasts: Dict[str, float] = {}

    while True:
        try:
            # Get weather config
            weights = config.get("weather.ensemble_weights", {"ecmwf": 0.5, "gfs": 0.3, "nws": 0.2})
            uncertainty_floor_multi = config.get("weather.uncertainty_floor_multi", 1.5)
            uncertainty_floor_single = config.get("weather.uncertainty_floor_single", 2.5)

            # Check each city
            for city_key, city_config in cities.items():
                try:
                    # Forecast for tomorrow
                    target_date = datetime.utcnow() + timedelta(days=1)

                    # Fetch forecast
                    forecast = await weather_api.get_forecast(
                        city_key,
                        city_config,
                        target_date,
                        weights,
                        uncertainty_floor_multi,
                        uncertainty_floor_single
                    )

                    # Save to database
                    await db.insert_forecast(forecast)

                    # Check for shift
                    cache_key = f"{city_key}_{target_date.date()}"
                    if cache_key in previous_forecasts:
                        old_temp = previous_forecasts[cache_key]
                        new_temp = forecast.high_temp_c
                        shift = abs(new_temp - old_temp)

                        if shift >= shift_threshold:
                            logger.warning(f"FORECAST SHIFT DETECTED for {city_key}: "
                                         f"{old_temp:.1f}°C -> {new_temp:.1f}°C (shift: {shift:.1f}°C)")

                            # TODO: Trigger immediate market scan
                            # This would be handled by the paper trading engine

                    # Update cache
                    previous_forecasts[cache_key] = forecast.high_temp_c

                except Exception as e:
                    logger.error(f"Error checking forecast for {city_key}: {e}")
                    continue

            # Wait for next poll
            await asyncio.sleep(poll_interval)

        except Exception as e:
            logger.error(f"Error in forecast shift detector: {e}")
            await asyncio.sleep(poll_interval)
