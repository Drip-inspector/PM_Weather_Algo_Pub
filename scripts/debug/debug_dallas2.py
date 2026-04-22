"""Debug Dallas Wunderground URL formats."""
import asyncio
import aiohttp
from bs4 import BeautifulSoup

async def try_url(url, desc):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=30) as response:
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                title = soup.find('title')
                title_text = title.get_text()[:60] if title else 'No title'
                
                temp_elem = soup.find(class_='current-temp')
                temp = temp_elem.get_text(strip=True) if temp_elem else 'Not found'
                
                print(f"{desc}:")
                print(f"  Title: {title_text}")
                print(f"  Temp: {temp}")
                print()
    except Exception as e:
        print(f"{desc}: Error - {e}")

async def main():
    urls = [
        ("https://www.wunderground.com/weather/us/dallas/KDFW", "us/dallas/KDFW"),
        ("https://www.wunderground.com/weather/us/tx/dallas/KDFW", "us/tx/dallas/KDFW"),
        ("https://www.wunderground.com/weather/KDFW", "Just KDFW"),
        ("https://www.wunderground.com/weather/us/dallas", "us/dallas"),
        ("https://www.wunderground.com/weather/32.9,-97.04", "Coords"),
    ]
    
    for url, desc in urls:
        await try_url(url, desc)

asyncio.run(main())
