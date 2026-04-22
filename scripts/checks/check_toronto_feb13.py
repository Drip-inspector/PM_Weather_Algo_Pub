#!/usr/bin/env python3
"""Check Toronto Feb 13 market resolution status."""
import requests

# Toronto Feb 13 market IDs (from the bracket parser)
# Need to find the actual market ID for the condition_id
# Let's search for Toronto Feb 13 markets

# First check if we can find the markets
search_url = "https://gamma-api.polymarket.com/events"
resp = requests.get(search_url, params={"closed": "true", "limit": 100}, timeout=30)

print("Searching for Toronto Feb 13 markets...")
if resp.status_code == 200:
    events = resp.json()
    for event in events:
        title = event.get('title', '')
        if 'Toronto' in title and 'February 13' in title:
            print(f"\nFound: {title}")
            markets = event.get('markets', [])
            for m in markets:
                question = m.get('question', '')
                resolved = m.get('resolved', False)
                outcome = m.get('outcome', '')
                print(f"  {question}")
                print(f"    Resolved: {resolved}, Outcome: {outcome}")
