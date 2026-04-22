#!/usr/bin/env python3
"""Check when Polymarket weather markets are created."""

import requests
from datetime import datetime, timedelta

# Use the Gamma API events endpoint
GAMMA_URL = "https://gamma-api.polymarket.com/events"

# Cities to check
cities = ["new-york-city", "dallas", "atlanta", "toronto"]

# Try fetching markets for Feb 14, 15, 16
today = datetime.utcnow()
month_names = {2: "february"}

def get_event_by_slug(slug):
    """Fetch event details by slug."""
    params = {"slug": slug}
    resp = requests.get(GAMMA_URL, params=params, timeout=10)
    if resp.status_code != 200:
        return None
    data = resp.json()
    if isinstance(data, list) and data:
        return data[0]
    return data if data else None

print("=" * 90)
print("POLYMARKET WEATHER MARKET CREATION TIMES")
print("=" * 90)

for day_offset in range(5):  # Check today through +4 days
    target_date = today + timedelta(days=day_offset)
    day = target_date.day
    year = target_date.year
    month = "february"
    
    print(f"\n--- Markets for {month.title()} {day}, {year} ---")
    
    for city in cities:
        slug = f"highest-temperature-in-{city}-on-{month}-{day}-{year}"
        event = get_event_by_slug(slug)
        
        if event:
            created = event.get("createdAt", "Unknown")
            title = event.get("title", slug)[:50]
            
            if created and created != "Unknown":
                try:
                    dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    created_str = dt.strftime("%Y-%m-%d %H:%M UTC")
                    
                    # Calculate how many days before resolution it was created
                    resolution_date = datetime(year, target_date.month, day)
                    lead_days = (resolution_date - dt.replace(tzinfo=None)).days
                    print(f"  {city:20} | Created: {created_str} | Lead: {lead_days}d")
                except Exception as e:
                    print(f"  {city:20} | Created: {created} (parse error)")
            else:
                print(f"  {city:20} | Created: Unknown")
        else:
            print(f"  {city:20} | NOT FOUND (slug: {slug})")

print("\n" + "=" * 90)
