#!/usr/bin/env python3
"""Check Polymarket market creation times for weather events."""

import requests
import json
from datetime import datetime

# Search for temperature markets
url = 'https://gamma-api.polymarket.com/events'
params = {
    'title_contains': 'temperature',
    'limit': 50,
    'active': True
}
resp = requests.get(url, params=params)
events = resp.json()

print(f"Found {len(events)} active temperature events")
print("=" * 90)

for event in events[:20]:
    title = event.get('title', 'No title')[:70]
    created = event.get('createdAt', 'Unknown')
    end_date = event.get('endDateIso', '')
    
    if created and created != 'Unknown':
        try:
            dt = datetime.fromisoformat(created.replace('Z', '+00:00'))
            created_str = dt.strftime('%Y-%m-%d %H:%M UTC')
        except:
            created_str = str(created)[:20]
    else:
        created_str = 'Unknown'
    
    end_str = end_date[:10] if end_date else 'N/A'
    
    print(f"{title}")
    print(f"  Created: {created_str} | Resolution date: {end_str}")
    
    # Calculate lead time (days between creation and resolution)
    if created and end_date:
        try:
            created_dt = datetime.fromisoformat(created.replace('Z', '+00:00'))
            end_dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            lead_days = (end_dt - created_dt).days
            print(f"  Lead time: ~{lead_days} days from creation to resolution")
        except:
            pass
    print()
