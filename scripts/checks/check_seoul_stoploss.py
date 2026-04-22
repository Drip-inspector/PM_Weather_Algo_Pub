import sqlite3
import os

# Check what DBs exist
print("Database files:")
for f in os.listdir('data'):
    if f.endswith('.db'):
        print(f"  {f}")
        conn = sqlite3.connect(f'data/{f}')
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [t[0] for t in cur.fetchall()]
        print(f"    Tables: {tables}")
        conn.close()

# Check live DB
print("\n" + "="*60)
print("Checking live database...")
print("="*60)

try:
    conn = sqlite3.connect('data/live_trades.db')
    cur = conn.cursor()
    
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [t[0] for t in cur.fetchall()]
    print(f"Tables: {tables}")
    
    if 'trades' in tables:
        cur.execute("SELECT * FROM trades WHERE market_question LIKE '%Seoul%' ORDER BY created_at DESC LIMIT 10")
        print("\nSeoul trades:")
        for row in cur.fetchall():
            print(f"  {row}")
    
    conn.close()
except Exception as e:
    print(f"Error: {e}")

# Check paper DB
print("\n" + "="*60)
print("Checking paper database...")
print("="*60)

try:
    conn = sqlite3.connect('data/paper_trades.db')
    cur = conn.cursor()
    
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [t[0] for t in cur.fetchall()]
    print(f"Tables: {tables}")
    
    conn.close()
except Exception as e:
    print(f"Error: {e}")

# Check stop loss status
print("\n" + "="*60)
print("Current forecast for Seoul...")
print("="*60)

try:
    from src.data.weather_api import WeatherAPI
    api = WeatherAPI()
    forecast = api.get_forecast("Seoul", days=1)
    print(f"Forecast: {forecast}")
except Exception as e:
    print(f"Error: {e}")
