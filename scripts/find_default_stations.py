import os
"""
Find the default weather station for each city using Weather.com location search.
This is what Wunderground uses when you search a city name.
"""

import urllib.request
import json
import urllib.parse

API_KEY = os.getenv("VISUAL_CROSSING_API_KEY") or os.environ.get("VC_API_KEY", "")
if not API_KEY:
    raise RuntimeError("Set VISUAL_CROSSING_API_KEY in your environment")

cities = [
    "Seoul, South Korea",
    "New York, NY",
    "Buenos Aires, Argentina",
    "Chicago, IL",
    "Dallas, TX",
    "Atlanta, GA",
    "Miami, FL",
    "Seattle, WA",
    "Los Angeles, CA",
    "Toronto, Canada",
    "London, UK",
    "Ankara, Turkey",
    "Wellington, New Zealand",
]

print("Finding default Wunderground stations for each city:")
print("=" * 70)

for city in cities:
    encoded_city = urllib.parse.quote(city)
    url = f"https://api.weather.com/v3/location/search?query={encoded_city}&language=en-US&format=json&apiKey={API_KEY}"
    headers = {"User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            loc = data.get("location", {})
            if loc and loc.get("address"):
                addr = loc["address"][0]
                place_id = loc.get("placeId", ["?"])[0]
                lat = loc.get("latitude", ["?"])[0]
                lon = loc.get("longitude", ["?"])[0]
                print(f"\n{city}:")
                print(f"  Default: {addr}")
                print(f"  PlaceID: {place_id}")
                print(f"  Coords: {lat}, {lon}")
            else:
                print(f"\n{city}: No results")
    except Exception as e:
        print(f"\n{city}: Error - {e}")
