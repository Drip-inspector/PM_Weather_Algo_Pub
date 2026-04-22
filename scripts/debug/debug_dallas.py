"""Debug Dallas Wunderground fetch."""
import asyncio
import aiohttp
from bs4 import BeautifulSoup

async def main():
    url = "https://www.wunderground.com/weather/us/dallas/KDFW"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=30) as response:
            html = await response.text()
            soup = BeautifulSoup(html, 'html.parser')
            
            # Get page title for verification
            title = soup.find('title')
            print(f"Page title: {title.get_text() if title else 'Not found'}")
            
            # Find current temp elements
            print("\nTemperature elements:")
            for elem in soup.find_all(class_=lambda c: c and 'temp' in c.lower() if c else False):
                text = elem.get_text(strip=True)
                classes = elem.get('class')
                if text and len(text) < 30:
                    print(f"  {classes}: '{text}'")
            
            # Find wu-value elements
            print("\nwu-value elements:")
            for elem in soup.find_all('span', class_='wu-value'):
                text = elem.get_text(strip=True)
                parent_class = elem.parent.get('class') if elem.parent else None
                if parent_class and 'temp' in str(parent_class).lower():
                    print(f"  temp wu-value: '{text}'")

asyncio.run(main())
