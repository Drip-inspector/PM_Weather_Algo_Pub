"""City name normalization utilities.

2026-02-17: Created to centralize city name normalization logic that was
previously duplicated across multiple files (forecast_stop_loss.py,
polymarket_api.py, wunderground_stop_loss.py).
"""

from typing import Optional


# Canonical city name mapping
# Keys: various forms that might appear in titles, slugs, or user input
# Values: canonical internal name used in cities.yaml
CITY_NAME_MAPPING = {
    # New York variants
    "new york city": "new_york",
    "new york": "new_york",
    "nyc": "new_york",
    "ny": "new_york",

    # Buenos Aires variants
    "buenos aires": "buenos_aires",
    "buenos-aires": "buenos_aires",

    # Los Angeles variants
    "los angeles": "los_angeles",
    "los-angeles": "los_angeles",
    "la": "los_angeles",
    "lax": "los_angeles",

    # San Francisco variants
    "san francisco": "san_francisco",
    "san-francisco": "san_francisco",
    "sf": "san_francisco",

    # Other cities (direct mapping)
    "london": "london",
    "miami": "miami",
    "chicago": "chicago",
    "seattle": "seattle",
    "toronto": "toronto",
    "dallas": "dallas",
    "atlanta": "atlanta",
    "seoul": "seoul",
    "ankara": "ankara",
    "wellington": "wellington",
    "denver": "denver",
    "boston": "boston",
    "phoenix": "phoenix",
}


def normalize_city_name(name: str) -> str:
    """Normalize a city name to canonical internal form.

    Handles various input formats:
    - "New York City" -> "new_york"
    - "buenos-aires" -> "buenos_aires"
    - "NYC" -> "new_york"
    - "London" -> "london"

    Args:
        name: City name in any format

    Returns:
        Canonical city name (lowercase with underscores)
    """
    if not name:
        return ""

    # Normalize to lowercase and strip whitespace
    normalized = name.lower().strip()

    # Check direct mapping first
    if normalized in CITY_NAME_MAPPING:
        return CITY_NAME_MAPPING[normalized]

    # Try replacing hyphens with spaces for lookup
    hyphen_replaced = normalized.replace("-", " ")
    if hyphen_replaced in CITY_NAME_MAPPING:
        return CITY_NAME_MAPPING[hyphen_replaced]

    # Try replacing underscores with spaces for lookup
    underscore_replaced = normalized.replace("_", " ")
    if underscore_replaced in CITY_NAME_MAPPING:
        return CITY_NAME_MAPPING[underscore_replaced]

    # Default: replace spaces/hyphens with underscores
    return normalized.replace(" ", "_").replace("-", "_")


def extract_city_from_title(title: str) -> Optional[str]:
    """Extract and normalize city name from a bracket/market title.

    Looks for patterns like:
    - "Will the highest temperature in Dallas be..."
    - "highest-temperature-in-nyc-on-..."

    Args:
        title: Market or bracket title

    Returns:
        Normalized city name, or None if not found
    """
    import re

    title_lower = title.lower()

    # Try pattern: "in {city} be" (from question titles)
    match = re.search(r'(?:temperature\s+)?in\s+([a-z\s]+?)\s+(?:be|on)', title_lower)
    if match:
        city_raw = match.group(1).strip()
        return normalize_city_name(city_raw)

    # Try pattern: "-in-{city}-on-" (from slugs)
    match = re.search(r'-in-([a-z-]+)-on-', title_lower)
    if match:
        city_raw = match.group(1).strip()
        return normalize_city_name(city_raw)

    # Try direct city name detection
    for variant, canonical in CITY_NAME_MAPPING.items():
        if variant in title_lower:
            return canonical

    return None


def is_valid_city(name: str) -> bool:
    """Check if a city name is recognized.

    Args:
        name: City name in any format

    Returns:
        True if the city is in our mapping
    """
    normalized = normalize_city_name(name)
    # Check if it's a known canonical name
    return normalized in set(CITY_NAME_MAPPING.values())
