"""Debug distance calculation."""
import sqlite3

# Check positions in DB
conn = sqlite3.connect('data/paper_trading.db')
cur = conn.cursor()
try:
    cur.execute("SELECT bracket_title, entry_price FROM positions WHERE status='open' AND bracket_title LIKE '%Toronto%' LIMIT 5")
    print("Toronto positions in DB:")
    for row in cur.fetchall():
        print(f"  {row}")
except Exception as e:
    print(f"DB error: {e}")

# Check forecast
from src.data.weather_api import WeatherService
ws = WeatherService()
forecast = ws.get_high_forecast("toronto", "2026-02-12")
print(f"\nForecast for Toronto Feb 12: {forecast.high_temp_c}°C ± {forecast.uncertainty_c}°C")

# Check bracket parsing
from src.data.polymarket_api import PolymarketAPI
api = PolymarketAPI()
markets = api.get_temperature_markets()
for m in markets:
    if "Toronto" in m.question and "February 12" in m.question:
        print(f"\nMarket: {m.question}")
        for b in m.brackets[:3]:  # First 3 brackets
            min_c, max_c = b.to_celsius()
            if min_c == float('-inf'):
                center = max_c
            elif max_c == float('inf'):
                center = min_c
            else:
                center = (min_c + max_c) / 2
            distance = abs(center - forecast.high_temp_c)
            print(f"  {b.title[:50]}: min={min_c}, max={max_c}, center={center}, distance={distance:.1f}°C")
