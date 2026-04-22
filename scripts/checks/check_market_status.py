import requests

# Check Feb 12 markets
markets = {
    '204120': 'Dallas Feb 12',
    '204117': 'Toronto Feb 12'
}

for market_id, name in markets.items():
    try:
        r = requests.get(f'https://clob.polymarket.com/markets/{market_id}')
        if r.status_code == 200:
            data = r.json()
            print(f'\n{name} (ID: {market_id}):')
            print(f'  End date: {data.get("end_date_iso", "N/A")}')
            print(f'  Active: {data.get("active", "N/A")}')
            print(f'  Closed: {data.get("closed", "N/A")}')
        else:
            print(f'{name}: HTTP {r.status_code}')
    except Exception as e:
        print(f'{name}: Error - {e}')

# Also check gamma API for resolution
print('\n--- Checking Gamma API ---')
r = requests.get('https://gamma-api.polymarket.com/events?active=false&closed=true&limit=50')
if r.status_code == 200:
    events = r.json()
    for event in events:
        title = event.get('title', '')
        if 'Dallas' in title and 'February 12' in title:
            print(f'Dallas Feb 12: {title}')
        if 'Toronto' in title and 'February 12' in title:
            print(f'Toronto Feb 12: {title}')
