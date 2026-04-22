#!/usr/bin/env python3
"""Find weather markets and check creation times."""

import requests
from datetime import datetime

# Get markets using the CLOB API
url = 'https://clob.polymarket.com/markets'
params = {
    'limit': 200,
    'active': True
}
headers = {'Accept': 'application/json'}
resp = requests.get(url, params=params, headers=headers)

if resp.status_code != 200:
    print(f"Error: {resp.status_code}")
    print(resp.text[:500])
    exit(1)

markets = resp.json()
print(f"Got {len(markets)} markets from CLOB API")

# Filter for weather markets (contain "temperature" or city names with temp patterns)
weather_keywords = ['temperature', 'High temp', 'NYC', 'Dallas', 'Atlanta', 'Toronto', 'Seoul', 'London']
weather_markets = []

for m in markets:
    question = m.get('question', '')
    for kw in weather_keywords:
        if kw.lower() in question.lower() and ('°' in question or 'temp' in question.lower()):
            weather_markets.append(m)
            break

print(f"Found {len(weather_markets)} weather-related markets")
print("=" * 90)

for m in weather_markets[:15]:
    question = m.get('question', 'N/A')[:70]
    created = m.get('createdAt')
    end_date = m.get('endDateIso') or m.get('end_date_iso')
    
    if created:
        try:
            # Handle timestamp in milliseconds or ISO format
            if isinstance(created, (int, float)):
                dt = datetime.fromtimestamp(created / 1000)
            else:
                dt = datetime.fromisoformat(str(created).replace('Z', '+00:00'))
            created_str = dt.strftime('%Y-%m-%d %H:%M UTC')
        except Exception as e:
            created_str = f"Parse error: {created}"
    else:
        created_str = 'N/A'
    
    print(f"{question}")
    print(f"  Created: {created_str}")
    if end_date:
        print(f"  End: {str(end_date)[:16]}")
    print()
