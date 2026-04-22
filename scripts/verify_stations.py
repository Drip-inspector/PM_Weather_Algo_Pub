import os
"""
Verify weather station mappings against Polymarket resolution source.
Tests multiple candidate stations per city to find the correct one.
"""

import urllib.request
import json
from datetime import datetime, timedelta

# Weather.com API key (public)
API_KEY = os.getenv("VISUAL_CROSSING_API_KEY") or os.environ.get("VC_API_KEY", "")
if not API_KEY:
    raise RuntimeError("Set VISUAL_CROSSING_API_KEY in your environment")

# Candidate stations per city (will test all and find best match)
CITY_STATIONS = {
    "new_york": [
        ("KLGA", "LaGuardia Airport"),
        ("KJFK", "JFK Airport"),
        ("KEWR", "Newark Airport"),
        ("KNYC", "Central Park"),
    ],
    "dallas": [
        ("KDFW", "DFW Airport"),
        ("KDAL", "Love Field"),
    ],
    "atlanta": [
        ("KATL", "Hartsfield-Jackson"),
    ],
    "chicago": [
        ("KORD", "O'Hare Airport"),
        ("KMDW", "Midway Airport"),
    ],
    "miami": [
        ("KMIA", "Miami International"),
        ("KFLL", "Fort Lauderdale"),
    ],
    "seattle": [
        ("KSEA", "Sea-Tac Airport"),
    ],
    "los_angeles": [
        ("KLAX", "LAX Airport"),
        ("KBUR", "Burbank"),
        ("KSNA", "John Wayne"),
    ],
    "toronto": [
        ("CYYZ", "Pearson Airport"),
        ("CYTZ", "Billy Bishop"),
    ],
    "london": [
        ("EGLL", "Heathrow"),
        ("EGKK", "Gatwick"),
        ("EGLC", "London City"),
    ],
    "seoul": [
        ("RKSI", "Incheon Airport"),  # Confirmed correct
        ("RKSS", "Gimpo Airport"),
    ],
    "buenos_aires": [
        ("SAEZ", "Ezeiza Airport"),
        ("SABE", "Aeroparque"),
    ],
    "ankara": [
        ("LTAC", "Esenboga Airport"),
    ],
    "wellington": [
        ("NZWN", "Wellington Airport"),
    ],
}

def get_daily_high(station_id: str, date: str, units: str = "e") -> dict:
    """Get daily high from Weather.com API."""
    # Format: STATION:9:COUNTRY
    url = f"https://api.weather.com/v1/location/{station_id}/observations/historical.json"
    url += f"?apiKey={API_KEY}&units={units}&startDate={date}&endDate={date}"
    
    headers = {"User-Agent": "Mozilla/5.0"}
    req = urllib.request.Request(url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            obs = data.get("observations", [])
            temps = [o["temp"] for o in obs if o.get("temp") is not None]
            if temps:
                return {
                    "high": max(temps),
                    "low": min(temps),
                    "obs_count": len(obs),
                    "temps": temps,
                }
    except Exception as e:
        return {"error": str(e)}
    
    return {"error": "No data"}

def main():
    # Test date - use yesterday for data availability
    test_date = (datetime.now() - timedelta(days=1)).strftime("%Y%m%d")
    print(f"Testing stations for date: {test_date}")
    print("=" * 70)
    
    for city, stations in CITY_STATIONS.items():
        print(f"\n{city.upper().replace('_', ' ')}:")
        print("-" * 40)
        
        # Determine units (metric for non-US cities)
        us_cities = ["new_york", "dallas", "atlanta", "chicago", "miami", "seattle", "los_angeles"]
        units = "e" if city in us_cities else "m"
        unit_label = "°F" if units == "e" else "°C"
        
        for station_code, station_name in stations:
            # Build full station ID
            if city == "toronto":
                station_id = f"{station_code}:9:CA"
            elif city == "london":
                station_id = f"{station_code}:9:GB"
            elif city == "seoul":
                station_id = f"{station_code}:9:KR"
            elif city == "buenos_aires":
                station_id = f"{station_code}:9:AR"
            elif city == "ankara":
                station_id = f"{station_code}:9:TR"
            elif city == "wellington":
                station_id = f"{station_code}:9:NZ"
            else:  # US cities
                station_id = f"{station_code}:9:US"
            
            result = get_daily_high(station_id, test_date, units)
            
            if "error" in result:
                print(f"  {station_code} ({station_name}): ERROR - {result['error']}")
            else:
                print(f"  {station_code} ({station_name}): High={result['high']}{unit_label}, Low={result['low']}{unit_label} ({result['obs_count']} obs)")

if __name__ == "__main__":
    main()
