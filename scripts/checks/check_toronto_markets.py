# -*- coding: utf-8 -*-
"""Check Toronto Feb 13 market prices."""
import requests
import json
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

print("=" * 70)
print("TORONTO FEB 13 - FORECAST VS MARKET PRICES")
print("=" * 70)

# 1. Get forecast
lat, lon = 43.6532, -79.3832
url = f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max&timezone=America/Toronto&forecast_days=3'
resp = requests.get(url)
data = resp.json()

print("\n1. CURRENT FORECAST (Open-Meteo):")
for date, temp in zip(data['daily']['time'], data['daily']['temperature_2m_max']):
    if '2026-02-13' in date:
        print(f"   Feb 13 High: {temp}C ({temp*9/5+32:.1f}F)")
        forecast = temp

# 2. Get hourly forecast
url2 = f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&hourly=temperature_2m&timezone=America/Toronto&forecast_days=2'
resp2 = requests.get(url2)
data2 = resp2.json()

print("\n2. HOURLY FORECAST (Feb 13 peak hours):")
feb13_temps = []
for time, temp in zip(data2['hourly']['time'], data2['hourly']['temperature_2m']):
    if '2026-02-13' in time:
        hour = int(time.split('T')[1].split(':')[0])
        if 12 <= hour <= 18:
            print(f"   {time}: {temp}C")
            feb13_temps.append(temp)

if feb13_temps:
    print(f"\n   Peak afternoon temp: {max(feb13_temps)}C")

# 3. Get market prices
print("\n3. POLYMARKET PRICES (Toronto Feb 13):")
url = 'https://gamma-api.polymarket.com/markets?closed=false&limit=100&tag=Weather'
resp = requests.get(url)
markets = resp.json()

toronto_feb13 = []
for m in markets:
    q = m.get('question', '')
    if 'Toronto' in q and 'February 13' in q:
        outcomes = m.get('outcomes', '[]')
        prices = m.get('outcomePrices', '[]')
        try:
            outcomes = json.loads(outcomes) if isinstance(outcomes, str) else outcomes
            prices = json.loads(prices) if isinstance(prices, str) else prices
            yes_price = float(prices[0]) if prices else 0
            no_price = float(prices[1]) if len(prices) > 1 else 0
            
            # Extract bracket temp
            bracket = q.split('be ')[-1].split(' on')[0] if 'be ' in q else q
            toronto_feb13.append((bracket, yes_price, no_price))
        except:
            pass

# Sort by YES price
toronto_feb13.sort(key=lambda x: -x[1])

print("   Bracket              | YES Price | NO Price")
print("   " + "-" * 50)
for bracket, yes, no in toronto_feb13:
    marker = " <-- OUR POSITION" if '0' in bracket or '2' in bracket else ""
    print(f"   {bracket:20s} | {yes:6.1%}   | {no:6.1%}{marker}")

# 4. Risk analysis
print("\n4. RISK ANALYSIS:")
print(f"   Forecast high: {forecast}C")
print(f"   We hold NO on 0C and NO on 2C")
print(f"")
if forecast < -1:
    print(f"   [SAFE] Forecast ({forecast}C) is well below both brackets (0C, 2C)")
    sigma = 1.1  # Winter Toronto sigma
    print(f"   Using winter sigma = {sigma}C")
    
    prob_0c = 1 - 0.5 * (1 + __import__('math').erf((0 - forecast) / (sigma * 1.414)))
    prob_2c = 1 - 0.5 * (1 + __import__('math').erf((2 - forecast) / (sigma * 1.414)))
    
    print(f"   P(temp >= 0C) = {prob_0c:.1%} -- if this happens, NO on 0C loses")
    print(f"   P(temp >= 2C) = {prob_2c:.1%} -- if this happens, NO on 2C loses")
    print(f"")
    print(f"   Our NO positions win if temp stays OUTSIDE the bracket.")
    print(f"   For 0C bracket: temp must NOT be exactly 0C")
    print(f"   For 2C bracket: temp must NOT be exactly 2C")
    print(f"")
    print(f"   With forecast at {forecast}C, both positions look SAFE.")
else:
    print(f"   [WARNING] Forecast near danger zone!")
