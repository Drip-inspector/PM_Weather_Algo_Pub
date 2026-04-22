"""Weather API integration with multi-provider routing.

Updated 2026-02-16: Single-source routing per city based on MAE backtest.
Each city routes to its optimal forecast provider.
"""

import asyncio
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import aiohttp
import numpy as np
import yaml
from loguru import logger

from ..core.models import Forecast


# =============================================================================
# CONFIG LOADING (cached at module level)
# =============================================================================

def _load_yaml_config(filename: str) -> dict:
    """Load YAML config file from config directory."""
    config_path = Path(__file__).parent.parent.parent / 'config' / filename
    with open(config_path) as f:
        return yaml.safe_load(f)

# Load configs once at import time (restart required for changes)
PROVIDER_ROUTING = _load_yaml_config('provider_routing.yaml')
SETTINGS = _load_yaml_config('settings.yaml')


def get_provider_for_city(city: str) -> dict:
    """Get the optimal provider config for a city.
    
    Returns provider name and config based on backtest MAE results.
    """
    for provider_name, config in PROVIDER_ROUTING.get('providers', {}).items():
        if city in config.get('cities', []):
            return {'name': provider_name, **config}
    
    # Fallback to open_meteo_default
    default = PROVIDER_ROUTING.get('providers', {}).get('open_meteo_default', {})
    return {'name': 'open_meteo_default', **default}


# =============================================================================
# PROVIDER-SPECIFIC FETCH FUNCTIONS
# =============================================================================

async def fetch_icon(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch ICON forecast from Open-Meteo.
    
    ICON (DWD Germany) - Best performer for most US cities.
    MAE: Seattle 0.45°C, NYC 0.60°C, Chicago 0.64°C, etc.
    """
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "auto",
            "models": "icon_seamless"
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"ICON fetch failed: {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    temp_c = temps[idx]

                    return Forecast(
                        city="",
                        target_date=target_date,
                        source="icon",
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,  # Safe default
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"Target date {target_str} not found in ICON response")
                    return None

    except Exception as e:
        logger.error(f"ICON fetch error: {e}")
        return None


async def fetch_gfs_seamless(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch GFS Seamless forecast from Open-Meteo.

    WARNING: Do not use for Seoul (5.24°C MAE spring), Wellington, Buenos Aires.
    """
    return await _fetch_open_meteo_model(lat, lon, target_date, "gfs_seamless", "gfs_seamless")


async def fetch_gem_seamless(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch GEM Seamless forecast from Open-Meteo (Canadian model)."""
    return await _fetch_open_meteo_model(lat, lon, target_date, "gem_seamless", "gem_seamless")


async def fetch_arpege_seamless(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch ARPEGE forecast from Open-Meteo (French model)."""
    return await _fetch_open_meteo_model(lat, lon, target_date, "arpege_seamless", "arpege_seamless")


async def fetch_ukmo_seamless(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch UKMO forecast from Open-Meteo (UK Met Office)."""
    return await _fetch_open_meteo_model(lat, lon, target_date, "ukmo_seamless", "ukmo_seamless")


async def fetch_gfs_hrrr(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch GFS+HRRR blend from Open-Meteo (US high-res)."""
    return await _fetch_open_meteo_model(lat, lon, target_date, "gfs_hrrr", "gfs_hrrr")


async def fetch_jma_seamless(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch JMA forecast from Open-Meteo (Japanese model).

    WARNING: Do not use for Toronto (4.28°C MAE summer), Seoul.
    """
    return await _fetch_open_meteo_model(lat, lon, target_date, "jma_seamless", "jma_seamless")


async def _fetch_open_meteo_model(
    lat: float, lon: float, target_date: datetime,
    source_name: str, model_param: str
) -> Optional[Forecast]:
    """Generic Open-Meteo model fetch with timeout and error handling."""
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "auto",
            "models": model_param
        }

        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.warning(f"{source_name} fetch failed: HTTP {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    temp_c = temps[idx]

                    return Forecast(
                        city="",
                        target_date=target_date,
                        source=source_name,
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,  # Will be overridden by caller
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"Target date {target_str} not in {source_name} response")
                    return None

    except asyncio.TimeoutError:
        logger.warning(f"{source_name} fetch timeout")
        return None
    except Exception as e:
        logger.warning(f"{source_name} fetch error: {e}")
        return None


async def fetch_visual_crossing(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch forecast from Visual Crossing API.
    
    Best for: London (0.39°C), Buenos Aires (0.96°C)
    Uses airport coordinates (lat/lon), not city names.
    """
    api_key = os.getenv('VC_API_KEY', '')
    
    date_str = target_date.strftime('%Y-%m-%d')
    location = f"{lat},{lon}"  # Use coordinates for accuracy
    
    url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{location}/{date_str}"
    params = {
        "unitGroup": "metric",
        "key": api_key,
        "include": "days"
    }
    
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"Visual Crossing fetch failed: {response.status}")
                    return None
                
                data = await response.json()
                
                if 'days' in data and len(data['days']) > 0:
                    temp_c = data['days'][0]['tempmax']
                    
                    return Forecast(
                        city="",
                        target_date=target_date,
                        source="visual_crossing",
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"No days data in VC response for {date_str}")
                    return None
                    
    except asyncio.TimeoutError:
        logger.error(f"Visual Crossing timeout for {location} {date_str}")
        return None
    except Exception as e:
        logger.error(f"Visual Crossing fetch error: {e}")
        return None


async def fetch_open_meteo_default(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch forecast from Open-Meteo using default best_match model.
    
    Used for: Wellington (0.57°C), Ankara (0.94°C)
    """
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "auto"
            # No models param = best_match default
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"Open-Meteo default fetch failed: {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    temp_c = temps[idx]

                    return Forecast(
                        city="",
                        target_date=target_date,
                        source="open_meteo",
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"Target date {target_str} not found in Open-Meteo response")
                    return None

    except Exception as e:
        logger.error(f"Open-Meteo default fetch error: {e}")
        return None


# =============================================================================
# LEGACY FUNCTIONS (for ensemble fallback)
# =============================================================================

async def fetch_ecmwf(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch ECMWF forecast from Open-Meteo (legacy ensemble source)."""
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "auto",
            "models": "ecmwf_ifs025"
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"ECMWF fetch failed: {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    temp_c = temps[idx]

                    return Forecast(
                        city="",
                        target_date=target_date,
                        source="ecmwf",
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"Target date {target_str} not found in ECMWF response")
                    return None

    except Exception as e:
        logger.error(f"ECMWF fetch error: {e}")
        return None


async def fetch_gfs(lat: float, lon: float, target_date: datetime) -> Optional[Forecast]:
    """Fetch GFS+HRRR forecast from Open-Meteo (legacy ensemble source)."""
    try:
        url = "https://api.open-meteo.com/v1/gfs"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "auto",
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"GFS fetch failed: {response.status}")
                    return None

                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    temp_c = temps[idx]

                    return Forecast(
                        city="",
                        target_date=target_date,
                        source="gfs",
                        high_temp_c=temp_c,
                        uncertainty_c=2.0,
                        timestamp=datetime.utcnow()
                    )
                else:
                    logger.warning(f"Target date {target_str} not found in GFS response")
                    return None

    except Exception as e:
        logger.error(f"GFS fetch error: {e}")
        return None


async def fetch_nws(city_config: Dict, target_date: datetime) -> Optional[Forecast]:
    """Fetch NWS forecast (US cities only, legacy ensemble source)."""
    if not city_config.get("nws_enabled", False):
        return None

    try:
        lat = city_config["lat"]
        lon = city_config["lon"]

        url = f"https://api.weather.gov/points/{lat},{lon}"
        headers = {"User-Agent": "(WeatherTradingBot, user@example.com)"}

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as response:
                if response.status != 200:
                    logger.error(f"NWS points fetch failed: {response.status}")
                    return None

                data = await response.json()
                forecast_url = data.get("properties", {}).get("forecast")

                if not forecast_url:
                    logger.error("NWS forecast URL not found")
                    return None

            async with session.get(forecast_url, headers=headers) as response:
                if response.status != 200:
                    logger.error(f"NWS forecast fetch failed: {response.status}")
                    return None

                data = await response.json()
                periods = data.get("properties", {}).get("periods", [])

                for period in periods:
                    period_start = datetime.fromisoformat(period["startTime"].replace("Z", "+00:00"))
                    if period_start.date() == target_date.date() and period.get("isDaytime", False):
                        temp_f = period.get("temperature")
                        if temp_f is not None:
                            temp_c = (temp_f - 32) * 5 / 9
                            return Forecast(
                                city="",
                                target_date=target_date,
                                source="nws",
                                high_temp_c=temp_c,
                                uncertainty_c=2.0,
                                timestamp=datetime.utcnow()
                            )

                logger.warning(f"Target date {target_date.date()} not found in NWS response")
                return None

    except Exception as e:
        logger.error(f"NWS fetch error: {e}")
        return None


def create_ensemble(forecasts: List[Forecast], weights: Dict[str, float],
                    uncertainty_floor_multi: float, uncertainty_floor_single: float,
                    city: str = None, lead_days: int = None) -> Forecast:
    """Create weighted ensemble from multiple forecasts (legacy fallback)."""
    if not forecasts:
        raise ValueError("No forecasts to ensemble")

    weighted_sum = 0.0
    weight_sum = 0.0

    for forecast in forecasts:
        weight = weights.get(forecast.source, 0.0)
        weighted_sum += forecast.high_temp_c * weight
        weight_sum += weight

    if weight_sum == 0:
        ensemble_temp = np.mean([f.high_temp_c for f in forecasts])
    else:
        ensemble_temp = weighted_sum / weight_sum

    if city and lead_days:
        from ..calibration import get_city_uncertainty
        target_date = forecasts[0].target_date if forecasts else None
        calibrated_sigma = get_city_uncertainty(
            city, lead_days, 
            default=uncertainty_floor_multi,
            target_date=target_date
        )
        uncertainty = calibrated_sigma
    else:
        temps = [f.high_temp_c for f in forecasts]
        model_spread = np.std(temps) if len(temps) > 1 else 0.0
        if len(forecasts) >= 2:
            uncertainty = max(model_spread, uncertainty_floor_multi)
        else:
            uncertainty = max(model_spread, uncertainty_floor_single)

    sources = [f.source for f in forecasts]
    raw_models = [{"source": f.source, "temp_c": f.high_temp_c} for f in forecasts]

    return Forecast(
        city=forecasts[0].city,
        target_date=forecasts[0].target_date,
        source=f"ensemble({','.join(sources)})",
        high_temp_c=ensemble_temp,
        uncertainty_c=uncertainty,
        timestamp=datetime.utcnow(),
        raw_models=raw_models
    )


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

async def get_forecast(city: str, city_config: Dict, target_date: datetime,
                       weights: Dict[str, float], uncertainty_floor_multi: float,
                       uncertainty_floor_single: float) -> Forecast:
    """Get forecast for a city using optimal provider routing.

    Routes each city to its best-performing forecast source based on
    MAE backtest results (9,500+ forecasts, Feb 2025 - Feb 2026).
    
    If routing.use_multi_provider is False in settings.yaml, falls back
    to legacy ECMWF+GFS+NWS ensemble for all cities.

    Args:
        city: City name
        city_config: City configuration dict (from cities.yaml)
        target_date: Target date for forecast
        weights: Ensemble weights (legacy, used for fallback)
        uncertainty_floor_multi: Uncertainty floor for multiple sources
        uncertainty_floor_single: Uncertainty floor for single source

    Returns:
        Forecast object with temperature and uncertainty
    """
    lat = city_config["lat"]
    lon = city_config["lon"]
    
    # Check rollback flag
    use_multi_provider = SETTINGS.get('routing', {}).get('use_multi_provider', True)
    
    if not use_multi_provider:
        # Legacy ensemble mode
        logger.info(f"Multi-provider disabled, using ensemble for {city}")
        return await _get_ensemble_forecast(
            city, city_config, target_date, weights,
            uncertainty_floor_multi, uncertainty_floor_single
        )
    
    # Get optimal provider for this city
    provider = get_provider_for_city(city)
    provider_name = provider['name']
    
    logger.info(f"Routing {city} to {provider_name}")
    
    # Fetch from appropriate provider
    forecast = None
    
    if provider_name == 'icon_seamless':
        forecast = await fetch_icon(lat, lon, target_date)

    elif provider_name == 'gem_seamless':
        forecast = await fetch_gem_seamless(lat, lon, target_date)

    elif provider_name == 'arpege_seamless':
        forecast = await fetch_arpege_seamless(lat, lon, target_date)

    elif provider_name == 'ukmo_seamless':
        forecast = await fetch_ukmo_seamless(lat, lon, target_date)

    elif provider_name == 'gfs_seamless':
        forecast = await fetch_gfs_seamless(lat, lon, target_date)

    elif provider_name == 'gfs_hrrr':
        forecast = await fetch_gfs_hrrr(lat, lon, target_date)

    elif provider_name == 'ecmwf_ifs025':
        forecast = await fetch_ecmwf(lat, lon, target_date)

    elif provider_name == 'jma_seamless':
        forecast = await fetch_jma_seamless(lat, lon, target_date)

    elif provider_name == 'visual_crossing':
        forecast = await fetch_visual_crossing(lat, lon, target_date)

    elif provider_name == 'open_meteo_default':
        forecast = await fetch_open_meteo_default(lat, lon, target_date)

    elif provider_name == 'ecmwf':
        forecast = await fetch_ecmwf(lat, lon, target_date)

    else:
        logger.warning(f"Unknown provider {provider_name}, using default")
        forecast = await fetch_open_meteo_default(lat, lon, target_date)
    
    # Handle provider failure - use city-specific fallback chain
    if forecast is None:
        logger.warning(f"Primary provider {provider_name} failed for {city}")
        fallback = await _get_fallback_forecast(
            city, city_config, target_date,
            uncertainty_floor_single, provider_name
        )
        if fallback:
            fallback.is_primary_provider = False  # Tag as fallback
            # Send Discord alert for fallback engagement
            await _send_fallback_alert(city, provider_name, fallback.source)
        return fallback
    
    # Set city and get calibrated uncertainty
    forecast.city = city
    
    from ..calibration import calculate_lead_days, get_city_uncertainty
    lead_days = calculate_lead_days(target_date)
    forecast.uncertainty_c = get_city_uncertainty(
        city, lead_days, 
        default=uncertainty_floor_single,
        target_date=target_date
    )
    
    logger.info(f"Forecast for {city} on {target_date.date()}: "
                f"{forecast.high_temp_c:.1f}°C ± {forecast.uncertainty_c:.1f}°C "
                f"(source: {forecast.source})")
    
    return forecast


async def _get_fallback_forecast(
    city: str,
    city_config: Dict,
    target_date: datetime,
    uncertainty_floor: float,
    failed_provider: str = None,
) -> Optional[Forecast]:
    """Try fallback providers in order for a city.

    Uses city-specific fallback chains to avoid known-bad providers.
    Applies fallback provider's calibrated sigma (not primary's).
    Returns None if all fallbacks fail (caller should HOLD position).

    Args:
        city: City name
        city_config: City configuration dict
        target_date: Target forecast date
        uncertainty_floor: Default uncertainty if no calibration available
        failed_provider: Name of provider that failed (to skip)

    Returns:
        Forecast with fallback provider's sigma, or None if all fail
    """
    lat = city_config["lat"]
    lon = city_config["lon"]

    # Get fallback chain from config
    fallback_chain = PROVIDER_ROUTING.get('fallback_chains', {}).get(city, [])
    exclusions = set(PROVIDER_ROUTING.get('provider_exclusions', {}).get(city, []))
    fallback_sigmas = PROVIDER_ROUTING.get('fallback_provider_sigma', {}).get(city, {})

    # Get primary provider to skip it
    primary = get_provider_for_city(city).get('name', '')

    # Build list of fallback providers to try (skip primary and failed)
    providers_to_try = []
    for p in fallback_chain:
        if p == primary or p == failed_provider:
            continue
        if p in exclusions:
            logger.debug(f"Skipping excluded provider {p} for {city}")
            continue
        providers_to_try.append(p)

    if not providers_to_try:
        logger.error(f"No fallback providers available for {city}")
        return None

    for provider_name in providers_to_try:
        logger.info(f"Trying fallback provider {provider_name} for {city}")

        try:
            forecast = await _fetch_by_provider_name(provider_name, lat, lon, target_date)

            if forecast:
                # Set city and source
                forecast.city = city
                forecast.source = f"{provider_name} (fallback)"

                # Use fallback provider's calibrated sigma if available
                if provider_name in fallback_sigmas:
                    forecast.uncertainty_c = fallback_sigmas[provider_name]
                    logger.info(f"Using fallback sigma {forecast.uncertainty_c:.2f} for {provider_name}")
                else:
                    # Fall back to primary city's seasonal calibration
                    from ..calibration import get_city_uncertainty
                    forecast.uncertainty_c = get_city_uncertainty(
                        city,
                        default=uncertainty_floor,
                        target_date=target_date
                    )
                    logger.info(f"Using primary city sigma {forecast.uncertainty_c:.2f} for fallback {provider_name}")

                logger.info(f"Fallback success: {city} using {provider_name} "
                           f"({forecast.high_temp_c:.1f}°C ± {forecast.uncertainty_c:.2f}°C)")
                return forecast

        except Exception as e:
            logger.warning(f"Fallback {provider_name} failed for {city}: {e}")
            continue

    logger.error(f"All fallback providers failed for {city}")
    return None


async def _fetch_by_provider_name(
    provider_name: str,
    lat: float,
    lon: float,
    target_date: datetime,
) -> Optional[Forecast]:
    """Fetch forecast from a specific provider by name.

    Maps provider names to their fetch functions.
    """
    if provider_name == 'icon_seamless':
        return await fetch_icon(lat, lon, target_date)
    elif provider_name == 'gem_seamless':
        return await fetch_gem_seamless(lat, lon, target_date)
    elif provider_name == 'arpege_seamless':
        return await fetch_arpege_seamless(lat, lon, target_date)
    elif provider_name == 'ukmo_seamless':
        return await fetch_ukmo_seamless(lat, lon, target_date)
    elif provider_name == 'gfs_seamless':
        return await fetch_gfs_seamless(lat, lon, target_date)
    elif provider_name == 'gfs_hrrr':
        return await fetch_gfs_hrrr(lat, lon, target_date)
    elif provider_name == 'ecmwf_ifs025':
        return await fetch_ecmwf(lat, lon, target_date)
    elif provider_name == 'jma_seamless':
        return await fetch_jma_seamless(lat, lon, target_date)
    else:
        logger.warning(f"Unknown provider: {provider_name}")
        return None


async def _send_fallback_alert(city: str, failed_provider: str, fallback_source: str):
    """Send Discord alert when fallback provider is engaged.

    Args:
        city: City name
        failed_provider: Name of provider that failed
        fallback_source: Source string from fallback forecast (includes " (fallback)")
    """
    try:
        from ..monitoring.alerts import send_discord_alert

        # Get webhook URL from settings
        webhook_url = SETTINGS.get('discord_webhook', '')

        message = (
            f"⚠️ **Fallback Provider Engaged**\n"
            f"```\n"
            f"City:           {city}\n"
            f"Primary Failed: {failed_provider}\n"
            f"Now Using:      {fallback_source}\n"
            f"Timestamp:      {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
            f"```"
        )
        await send_discord_alert(webhook_url, message)
        logger.info(f"Sent Discord alert for fallback engagement: {city}")

    except Exception as e:
        logger.warning(f"Failed to send Discord fallback alert: {e}")


async def _get_ensemble_forecast(city: str, city_config: Dict, target_date: datetime,
                                  weights: Dict[str, float], uncertainty_floor_multi: float,
                                  uncertainty_floor_single: float) -> Forecast:
    """Get forecast using legacy ensemble (fallback mode - DEPRECATED)."""
    lat = city_config["lat"]
    lon = city_config["lon"]

    tasks = [
        fetch_ecmwf(lat, lon, target_date),
        fetch_gfs(lat, lon, target_date),
        fetch_nws(city_config, target_date)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    forecasts = []
    for result in results:
        if isinstance(result, Forecast):
            result.city = city
            forecasts.append(result)
        elif isinstance(result, Exception):
            logger.error(f"Forecast fetch exception: {result}")

    if not forecasts:
        raise ValueError(f"No forecasts available for {city}")

    from ..calibration import calculate_lead_days
    lead_days = calculate_lead_days(target_date)

    ensemble = create_ensemble(
        forecasts, weights, 
        uncertainty_floor_multi, uncertainty_floor_single,
        city=city, lead_days=lead_days
    )

    logger.info(f"Ensemble forecast for {city} on {target_date.date()}: "
                f"{ensemble.high_temp_c:.1f}°C ± {ensemble.uncertainty_c:.1f}°C "
                f"(sources: {len(forecasts)})")

    return ensemble
