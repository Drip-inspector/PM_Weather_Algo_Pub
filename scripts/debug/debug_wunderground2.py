"""Debug Wunderground URL formats."""
import asyncio
import aiohttp
from bs4 import BeautifulSoup

async def try_url(url, desc):
    """Try a URL and show what we get."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=30) as response:
                if response.status != 200:
                    print(f"{desc}: HTTP {response.status}")
                    return
                
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                # Get page title
                title = soup.find('title')
                title_text = title.get_text()[:80] if title else 'No title'
                
                # Look for current temp
                current_temp = soup.find('span', class_='wu-value-to')
                temp_text = current_temp.get_text() if current_temp else 'Not found'
                
                # Look for location name
                location = soup.find(class_=lambda c: c and 'location' in c.lower() if c else False)
                loc_text = location.get_text()[:50] if location else 'Not found'
                
                print(f"{desc}:")
                print(f"  Title: {title_text}")
                print(f"  Temp: {temp_text}")
                print(f"  Location hint: {loc_text}")
                print()
    except Exception as e:
        print(f"{desc}: Error - {e}")

async def main():
    # Try different URL formats for Seoul
    urls = [
        ("https://www.wunderground.com/weather/kr/seoul/RKSI", "Seoul via city/ICAO"),
        ("https://www.wunderground.com/weather/kr/incheon/RKSI", "Incheon via city/ICAO"),
        ("https://www.wunderground.com/weather/RKSI", "Just ICAO"),
        ("https://www.wunderground.com/cgi-bin/findweather/getForecast?query=RKSI", "Query ICAO"),
        ("https://www.wunderground.com/weather/kr/seoul", "Seoul city only"),
    ]
    
    for url, desc in urls:
        await try_url(url, desc)

asyncio.run(main())
