"""Load calibration data for city-specific uncertainty values.

Supports both:
1. Seasonal calibration (calibration_seasonal.yaml) - preferred
2. Legacy lead-time calibration (calibration.yaml) - fallback
"""

from pathlib import Path
from typing import Dict, Optional
from datetime import datetime, timezone
import yaml
from loguru import logger


# Global caches
_calibration_data: Optional[Dict] = None
_seasonal_data: Optional[Dict] = None
_sigma_buffer_multiplier: Optional[float] = None

# City latitudes for hemisphere detection
CITY_LATITUDES = {
    "ankara": 39.93,
    "atlanta": 33.75,
    "buenos_aires": -34.60,
    "chicago": 41.88,
    "dallas": 32.78,
    "london": 51.51,
    "los_angeles": 34.05,
    "miami": 25.76,
    "new_york": 40.71,
    "paris": 48.86,
    "seattle": 47.61,
    "seoul": 37.57,
    "toronto": 43.65,
    "wellington": -41.29,
}


def get_season(date: datetime = None, lat: float = 45.0) -> str:
    """Get season from date, accounting for hemisphere.
    
    Args:
        date: Date to check (default: now)
        lat: Latitude for hemisphere detection
        
    Returns:
        'winter', 'spring', 'summer', or 'fall'
    """
    if date is None:
        date = datetime.now(timezone.utc)
    
    month = date.month
    
    # Southern hemisphere has reversed seasons
    if lat < 0:
        if month in [12, 1, 2]:
            return 'summer'
        elif month in [3, 4, 5]:
            return 'fall'
        elif month in [6, 7, 8]:
            return 'winter'
        else:
            return 'spring'
    else:  # Northern hemisphere
        if month in [12, 1, 2]:
            return 'winter'
        elif month in [3, 4, 5]:
            return 'spring'
        elif month in [6, 7, 8]:
            return 'summer'
        else:
            return 'fall'


def load_seasonal_calibration(config_path: Optional[str] = None) -> Dict:
    """Load seasonal calibration data from YAML file.
    
    Args:
        config_path: Path to calibration_seasonal.yaml
        
    Returns:
        Dict with city -> season -> sigma
    """
    global _seasonal_data
    
    if _seasonal_data is not None:
        return _seasonal_data
    
    if config_path is None:
        config_path = Path(__file__).parent.parent.parent / "config" / "calibration_seasonal.yaml"
    else:
        config_path = Path(config_path)
    
    if not config_path.exists():
        logger.debug(f"Seasonal calibration file not found: {config_path}")
        return {}
    
    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)
        # The file format is city -> season -> sigma directly
        _seasonal_data = {k: v for k, v in data.items() if isinstance(v, dict)}
        logger.info(f"Loaded seasonal calibration for {len(_seasonal_data)} cities")
        return _seasonal_data
    except Exception as e:
        logger.error(f"Failed to load seasonal calibration: {e}")
        return {}


def load_calibration(config_path: Optional[str] = None) -> Dict:
    """Load legacy calibration data from YAML file (lead-time based).
    
    Args:
        config_path: Path to calibration.yaml (default: config/calibration.yaml)
        
    Returns:
        Dict with city -> lead_days -> sigma/bias data
    """
    global _calibration_data
    
    if _calibration_data is not None:
        return _calibration_data
    
    if config_path is None:
        config_path = Path(__file__).parent.parent.parent / "config" / "calibration.yaml"
    else:
        config_path = Path(config_path)
    
    if not config_path.exists():
        logger.warning(f"Calibration file not found: {config_path}")
        return {}
    
    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)
        _calibration_data = data.get("cities", {})
        logger.info(f"Loaded calibration data for {len(_calibration_data)} cities")
        return _calibration_data
    except Exception as e:
        logger.error(f"Failed to load calibration: {e}")
        return {}


def _get_seasonal_entry(city: str, target_date: datetime = None,
                        lead_days: int = 1) -> Optional[Dict]:
    """Get the seasonal calibration entry for a city and date.

    Returns the raw entry (either a float for legacy format, or a dict
    with 'sigma' and 'bias' keys for the new format). Returns None if
    no seasonal data found.

    For lead_days >= 2, checks for lead_2d sub-section first (48h-specific
    calibration), falling back to the standard 24h values.
    """
    city_key = city.lower().replace(" ", "_").replace("-", "_")
    seasonal = load_seasonal_calibration()
    if city_key not in seasonal:
        return None

    lat = CITY_LATITUDES.get(city_key, 45.0)
    season = get_season(target_date, lat)

    city_data = seasonal[city_key]

    # For 2+ day lead, prefer lead_2d-specific calibration if available
    if lead_days >= 2 and "lead_2d" in city_data:
        lead_2d = city_data["lead_2d"]
        if season in lead_2d and lead_2d[season] is not None:
            logger.debug(f"Using 48h calibration for {city} ({season})")
            return lead_2d[season]

    # Standard 24h calibration (or fallback for cities without 48h data)
    if season in city_data and city_data[season] is not None:
        return city_data[season]
    return None


def _get_sigma_buffer_multiplier() -> float:
    """Load sigma buffer multiplier from config (cached after first call)."""
    global _sigma_buffer_multiplier
    if _sigma_buffer_multiplier is not None:
        return _sigma_buffer_multiplier

    try:
        config_path = Path(__file__).parent.parent.parent / "config" / "settings.yaml"
        with open(config_path) as f:
            settings = yaml.safe_load(f)
        _sigma_buffer_multiplier = settings.get("calibration", {}).get("sigma_buffer_multiplier", 1.0)
    except Exception:
        _sigma_buffer_multiplier = 1.0

    if _sigma_buffer_multiplier != 1.0:
        logger.info(f"Sigma buffer multiplier: {_sigma_buffer_multiplier:.2f}x")
    return _sigma_buffer_multiplier


def get_city_uncertainty(city: str, lead_days: int = 1, default: float = 1.5,
                         target_date: datetime = None) -> float:
    """Get calibrated uncertainty (sigma) for a city.

    Uses seasonal calibration if available, falls back to lead-time calibration.
    Handles both old format (bare float) and new format ({sigma, bias} dict).

    Args:
        city: City name (lowercase, e.g., 'dallas', 'new_york')
        lead_days: Days until target date (1, 2, or 3) - used for legacy fallback
        default: Fallback if city not in calibration
        target_date: Target date for seasonal lookup (default: now)

    Returns:
        Calibrated sigma in °C
    """
    # Try seasonal calibration first (preferred), with lead-time awareness
    entry = _get_seasonal_entry(city, target_date, lead_days=lead_days)
    if entry is not None:
        # New format: {sigma: x, bias: y} or legacy format: bare float
        if isinstance(entry, dict):
            sigma = entry.get("sigma", default)
        else:
            sigma = float(entry)
        sigma *= _get_sigma_buffer_multiplier()
        lat = CITY_LATITUDES.get(city.lower().replace(" ", "_").replace("-", "_"), 45.0)
        season = get_season(target_date, lat)
        logger.debug(f"Using seasonal σ={sigma:.2f}°C for {city} ({season}, lead={lead_days}d)")
        return sigma

    # Fallback to legacy lead-time calibration
    city_key = city.lower().replace(" ", "_").replace("-", "_")
    calibration = load_calibration()
    if city_key in calibration:
        lead_key = f"lead_{lead_days}d"
        city_data = calibration[city_key]

        if lead_key in city_data:
            sigma = city_data[lead_key].get("sigma", default)
            sigma *= _get_sigma_buffer_multiplier()
            logger.debug(f"Using lead-time σ={sigma:.2f}°C for {city} lead={lead_days}d")
            return sigma

        # Fall back to closest lead time
        available = [k for k in city_data.keys() if k.startswith("lead_")]
        if available:
            lead_key = available[0]
            sigma = city_data[lead_key].get("sigma", default)
            sigma *= _get_sigma_buffer_multiplier()
            return sigma

    logger.debug(f"No calibration for {city}, using default {default}°C")
    return default


def get_city_bias(city: str, lead_days: int = 1, default: float = 0.0,
                  target_date: datetime = None) -> float:
    """Get calibrated bias for a city.

    Bias = average(actual - forecast), so positive bias means forecasts run cold.
    Uses seasonal calibration (V2, per-provider) if available, falls back to
    legacy lead-time calibration (V1, ensemble).

    Args:
        city: City name
        lead_days: Days until target date (used for legacy fallback)
        default: Fallback bias
        target_date: Target date for seasonal lookup (default: now)

    Returns:
        Bias in °C (positive = forecast under-predicts)
    """
    # Try seasonal calibration first (has per-provider bias matched to routing)
    entry = _get_seasonal_entry(city, target_date, lead_days=lead_days)
    if entry is not None and isinstance(entry, dict) and "bias" in entry:
        bias = entry["bias"]
        lat = CITY_LATITUDES.get(city.lower().replace(" ", "_").replace("-", "_"), 45.0)
        season = get_season(target_date, lat)
        logger.debug(f"Using seasonal bias={bias:+.2f}°C for {city} ({season})")
        return bias

    # Fallback to legacy lead-time calibration
    city_key = city.lower().replace(" ", "_").replace("-", "_")
    calibration = load_calibration()

    if city_key not in calibration:
        return default

    lead_key = f"lead_{lead_days}d"
    city_data = calibration[city_key]

    if lead_key not in city_data:
        return default

    return city_data[lead_key].get("bias", default)


def calculate_lead_days(target_date, current_date=None) -> int:
    """Calculate lead days from current date to target date.
    
    Returns 1, 2, or 3 (clamped).
    """
    if current_date is None:
        current_date = datetime.now(timezone.utc).date()
    
    if hasattr(target_date, 'date'):
        target_date = target_date.date()
    if hasattr(current_date, 'date'):
        current_date = current_date.date()
    
    delta = (target_date - current_date).days
    
    # Clamp to 1-3
    return max(1, min(3, delta))


def reload_calibration():
    """Force reload of calibration data (useful after updates)."""
    global _calibration_data, _seasonal_data, _sigma_buffer_multiplier
    _calibration_data = None
    _seasonal_data = None
    _sigma_buffer_multiplier = None
    load_seasonal_calibration()
    load_calibration()
