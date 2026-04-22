import os
"""
Get the weather station used for each city's place ID.
"""

import urllib.request
import json

API_KEY = os.getenv("VISUAL_CROSSING_API_KEY") or os.environ.get("VC_API_KEY", "")
if not API_KEY:
    raise RuntimeError("Set VISUAL_CROSSING_API_KEY in your environment")

# Place IDs from location search
locations = {
    "Seoul": "bcf9c3c268f09aa5353d6d374302bd3c826ea47577a25f549d7e8997f6e6da45",
    "New York": "98e8083bb7de0fc467fd1e22a1692f8f200343e4e0acc3b3fc31e71d29113b54",
    "Buenos Aires": "2447e41747ecf3ceead70ef4a5d89867e3a9cb3f1e92b0ddfce326652eb6c46e",
    "Chicago": "4c9ff75840c6ce23fa10812d0f14b605af47896e9ca3fd59abdb9edd1b9d486a",
    "Dallas": "83cda9fc80bff5810fddd0caf822ff85fa86ee65652061b3069426f31d9e9d2c",
    "Atlanta": "7bcbebbd6bf18927b5c2431a59c9ef9c6fb7bfa2cee3421325adb32b4d1dfde5",
    "Miami": "92cba1c3903ca3481419603edf4cce05fa6181189af9e61839ba3c941b378871",
    "Seattle": "0e671a013769a86a69535aacb59b4c5fe0d4c9ea059a089d346d96d2bb64b689",
    "Los Angeles": "4facbbbb39938d43bf8e8f58a2f32dc61b6fd97d57c89ed8fd3ecbd8079003da",
    "Toronto": "b7336def86611c33dd6c1c04d682625cfe24acf572c7227b47a63d346661c06e",
    "London": "0b8697c01baca04214b4abd206319d3eba60db5fb05c191012c4e02f6bdb23a4",
    "Ankara": "7f6d21f7b08cf5eb15d1371590e895e74304f3972a925eacf3fc914bec2c7464",
    "Wellington": "4c8e0842a759c6f52801bfaf9edea87b076c28a46e6f78d92330004db6653c6d",
}

print("Mapping place IDs to weather stations:")
print("=" * 70)

for city, place_id in locations.items():
    # Try to get current observations which will reveal the station
    url = f"https://api.weather.com/v3/wx/observations/current?placeid={place_id}&units=e&language=en-US&format=json&apiKey={API_KEY}"
    headers = {"User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            station = data.get("stationID") or data.get("obsId") or "Unknown"
            station_name = data.get("observationTimeLocal", "?").split("T")[0]
            print(f"{city}: Station = {station}")
    except Exception as e:
        print(f"{city}: Error - {e}")
