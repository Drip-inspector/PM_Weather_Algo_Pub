import os
"""
Get historical data using lat/lon geocoding to find the station Weather.com uses.
"""

import urllib.request
import json

API_KEY = os.getenv("VISUAL_CROSSING_API_KEY") or os.environ.get("VC_API_KEY", "")
if not API_KEY:
    raise RuntimeError("Set VISUAL_CROSSING_API_KEY in your environment")

# City coordinates from location search
cities = {
    "Seoul": (37.567, 126.978, "m"),
    "New York": (40.713, -74.006, "e"),
    "Buenos Aires": (-34.608, -58.437, "m"),
    "Chicago": (41.882, -87.632, "e"),
    "Dallas": (32.781, -96.8, "e"),
    "Atlanta": (33.751, -84.39, "e"),
    "Miami": (25.773, -80.192, "e"),
    "Seattle": (47.603, -122.33, "e"),
    "Los Angeles": (34.048, -118.254, "e"),
    "Toronto": (43.648, -79.384, "m"),
    "London": (51.507, -0.128, "m"),
    "Ankara": (39.921, 32.854, "m"),
    "Wellington": (-41.286, 174.777, "m"),
}

print("Finding stations via geocode lookup (Feb 14 data):")
print("=" * 70)

for city, (lat, lon, units) in cities.items():
    url = f"https://api.weather.com/v1/geocode/{lat}/{lon}/observations/historical.json?apiKey={API_KEY}&units={units}&startDate=20260214&endDate=20260214"
    headers = {"User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            obs = data.get("observations", [])
            if obs:
                station = obs[0].get("obs_id", "?")
                name = obs[0].get("obs_name", "?")
                temps = [o["temp"] for o in obs if o.get("temp") is not None]
                unit_label = "F" if units == "e" else "C"
                high = max(temps) if temps else "?"
                print(f"{city}: {station} ({name}) - High: {high}{unit_label}")
            else:
                print(f"{city}: No observations")
    except Exception as e:
        print(f"{city}: Error - {e}")
