import requests

# Check if markets are resolved and what the resolution was
# Use gamma API

markets = [
    ('204120', 'Dallas Feb 12'),
    ('204117', 'Toronto Feb 12'),
]

# Get market info from gamma
for market_id, name in markets:
    # First try to get the event
    try:
        # Search for the market in gamma
        r = requests.get(f'https://gamma-api.polymarket.com/markets/{market_id}')
        if r.status_code == 200:
            data = r.json()
            print(f'\n{name}:')
            print(f'  Question: {data.get("question", "N/A")}')
            print(f'  Resolution: {data.get("resolution", "N/A")}')
            print(f'  Outcome: {data.get("outcome", "N/A")}')
            print(f'  End date: {data.get("endDate", "N/A")}')
        else:
            print(f'{name}: Not found on gamma (status {r.status_code})')
    except Exception as e:
        print(f'{name}: Error - {e}')

# Also try strapi
print('\n--- Checking Strapi API ---')
for market_id, name in markets:
    try:
        r = requests.get(f'https://strapi-matic.poly.market/markets/{market_id}')
        if r.status_code == 200:
            data = r.json()
            print(f'\n{name}:')
            print(f'  Question: {data.get("question", "N/A")}')
            print(f'  Resolved: {data.get("resolved", "N/A")}')
            if data.get('outcomes'):
                print(f'  Outcomes: {data.get("outcomes")}')
        else:
            print(f'{name}: Not found on strapi (status {r.status_code})')
    except Exception as e:
        print(f'{name}: Error - {e}')
