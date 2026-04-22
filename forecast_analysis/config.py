"""Configuration for multi-model forecast analysis."""

import os

# API Keys
VISUAL_CROSSING_KEY = os.environ.get("VISUAL_CROSSING_API_KEY", "")

# Date range
DAYS_TO_ANALYZE = 90

# Cities with coordinates and stations
CITIES = {
    "new_york": {"lat": 40.7769, "lon": -73.8740, "station": "KLGA:9:US", "name": "New York"},
    "dallas": {"lat": 32.8471, "lon": -96.8518, "station": "KDAL:9:US", "name": "Dallas"},
    "atlanta": {"lat": 33.6407, "lon": -84.4277, "station": "KATL:9:US", "name": "Atlanta"},
    "chicago": {"lat": 41.9742, "lon": -87.9073, "station": "KORD:9:US", "name": "Chicago"},
    "miami": {"lat": 25.7959, "lon": -80.2870, "station": "KMIA:9:US", "name": "Miami"},
    "seattle": {"lat": 47.4502, "lon": -122.3088, "station": "KSEA:9:US", "name": "Seattle"},
    "los_angeles": {"lat": 33.9425, "lon": -118.4081, "station": "KLAX:9:US", "name": "Los Angeles"},
    "toronto": {"lat": 43.6777, "lon": -79.6248, "station": "CYYZ:9:CA", "name": "Toronto"},
    "london": {"lat": 51.5053, "lon": 0.0553, "station": "EGLC:9:GB", "name": "London"},
    "seoul": {"lat": 37.4691, "lon": 126.4505, "station": "RKSI:9:KR", "name": "Seoul"},
    "buenos_aires": {"lat": -34.8222, "lon": -58.5358, "station": "SAEZ:9:AR", "name": "Buenos Aires"},
    "ankara": {"lat": 40.1281, "lon": 32.9951, "station": "LTAC:9:TR", "name": "Ankara"},
    "wellington": {"lat": -41.3272, "lon": 174.8050, "station": "NZWN:9:NZ", "name": "Wellington"},
}

# US-only cities (for HRRR/NAM)
US_CITIES = ["new_york", "dallas", "atlanta", "chicago", "miami", "seattle", "los_angeles"]
NORTH_AMERICA_CITIES = US_CITIES + ["toronto"]

# Forecast models to test
MODELS = {
    # Open-Meteo Historical Forecast API models
    "gfs": {
        "name": "GFS (NOAA)",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "gfs_seamless"},
        "coverage": "global",
    },
    "ecmwf": {
        "name": "ECMWF IFS",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "ecmwf_ifs"},
        "coverage": "global",
    },
    "icon_global": {
        "name": "ICON Global (DWD)",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "icon_seamless"},
        "coverage": "global",
    },
    "ukmo": {
        "name": "UK Met Office",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "ukmo_seamless"},
        "coverage": "global",
    },
    "jma": {
        "name": "JMA (Japan)",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "jma_seamless"},
        "coverage": "global",
    },
    "gem": {
        "name": "GEM (Canada)",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "gem_seamless"},
        "coverage": "global",
    },
    "meteofrance": {
        "name": "Meteo-France ARPEGE",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "meteofrance_seamless"},
        "coverage": "global",
    },
    "hrrr": {
        "name": "HRRR (US High-Res)",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "gfs_hrrr"},
        "coverage": "us_only",
    },
    "best_match": {
        "name": "Open-Meteo Best Match",
        "endpoint": "https://historical-forecast-api.open-meteo.com/v1/forecast",
        "params": {"models": "best_match"},
        "coverage": "global",
    },
    # Visual Crossing
    "visual_crossing": {
        "name": "Visual Crossing",
        "endpoint": "visual_crossing",  # Special handling
        "coverage": "global",
    },
}

# Database path
DB_PATH = "forecast_analysis/analysis.db"
