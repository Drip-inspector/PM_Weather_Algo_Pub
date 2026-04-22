"""Check Feb 12 resolutions."""
import asyncio
import aiohttp

async def check_weather():
    # Check actual weather for Feb 12
    cities = [
        ('Dallas', 32.78, -96.80, 'America/Chicago'),
        ('Toronto', 43.65, -79.38, 'America/Toronto'),
    ]
    
    async with aiohttp.ClientSession() as session:
        for city_name, lat, lon, tz in cities:
            url = 'https://archive-api.open-meteo.com/v1/archive'
            params = {
                'latitude': lat,
                'longitude': lon,
                'daily': 'temperature_2m_max',
                'start_date': '2026-02-12',
                'end_date': '2026-02-12',
                'timezone': tz,
            }
            
            async with session.get(url, params=params) as resp:
                data = await resp.json()
                daily = data.get('daily', {})
                temps = daily.get('temperature_2m_max', [])
                
                print(f'=== {city_name.upper()} FEB 12 ===')
                if temps and temps[0] is not None:
                    temp_c = temps[0]
                    temp_f = temp_c * 9/5 + 32
                    print(f'Actual high: {temp_c:.1f}C ({temp_f:.1f}F)')
                    
                    if city_name == 'Dallas':
                        print()
                        print('Our positions:')
                        # NO 76-77F wins if temp < 76 or temp >= 78
                        win_76_77 = temp_f < 76 or temp_f >= 78
                        win_78_79 = temp_f < 78 or temp_f >= 80
                        print(f'  NO 76-77F (24.4-25.0C): {"WIN" if win_76_77 else "LOSS"} (actual {temp_f:.1f}F)')
                        print(f'  NO 78-79F (25.6-26.1C): {"WIN" if win_78_79 else "LOSS"} (actual {temp_f:.1f}F)')
                    
                    if city_name == 'Toronto':
                        print()
                        print('Our positions:')
                        # NO -2C wins if temp is not -2C (i.e., < -2.5 or >= -1.5)
                        win_neg2 = temp_c < -2.5 or temp_c >= -1.5
                        print(f'  NO -2C: {"WIN" if win_neg2 else "LOSS"} (actual {temp_c:.1f}C)')
                else:
                    print('Data not yet available')
                print()

asyncio.run(check_weather())
