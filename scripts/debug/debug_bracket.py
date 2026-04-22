"""Debug bracket parsing with city config."""
from src.data.bracket_parser import parse_bracket, detect_bracket_type
from src.data.polymarket_api import CITY_CONFIG

# Test with city-specific temp units
test_cases = [
    ("Will the highest temperature in Toronto be -4°C on February 12?", "toronto"),
    ("Will the highest temperature in Miami be 75°F on February 12?", "miami"),
    ("Will the highest temperature in London be 10°C on February 12?", "london"),
    ("Will the highest temperature in NYC be 35°F on February 12?", "new_york"),
]

for title, city_key in test_cases:
    try:
        # Get temp_unit from city config (as production code would)
        city_config = CITY_CONFIG.get(city_key.lower().replace(" ", "_").replace("-", "_"), {})
        city_temp_unit = city_config.get("temp_unit")
        
        bracket = parse_bracket(title, temp_unit_override=city_temp_unit)
        min_c, max_c = bracket.to_celsius()
        
        if min_c == float('-inf'):
            center = max_c
        elif max_c == float('inf'):
            center = min_c
        else:
            center = (min_c + max_c) / 2
            
        print(f"City: {city_key} (config unit: {city_temp_unit})")
        print(f"  Title: {title[:60]}")
        print(f"  Parsed: {bracket.min_temp} / {bracket.max_temp} {bracket.temp_unit}")
        print(f"  Celsius: {min_c:.1f} / {max_c:.1f}")
        print(f"  Center: {center:.1f}°C")
        print()
    except Exception as e:
        print(f"City: {city_key}")
        print(f"  ERROR: {e}")
        print()
