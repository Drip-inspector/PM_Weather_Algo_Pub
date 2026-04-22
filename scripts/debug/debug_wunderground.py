"""Debug Wunderground HTML parsing."""
import asyncio
import aiohttp
from bs4 import BeautifulSoup
import re

async def main():
    # Seoul - Incheon
    url = "https://www.wunderground.com/weather/kr/RKSI"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=30) as response:
            html = await response.text()
            soup = BeautifulSoup(html, 'html.parser')
            
            print("Looking for temperature elements...\n")
            
            # Find all elements with 'temp' in class
            for elem in soup.find_all(class_=lambda c: c and 'temp' in c.lower() if c else False):
                text = elem.get_text(strip=True)
                if text and len(text) < 20:
                    print(f"Class with 'temp': {elem.get('class')} -> '{text}'")
            
            print("\n" + "="*50)
            
            # Look for wu-value spans
            for elem in soup.find_all('span', class_='wu-value'):
                text = elem.get_text(strip=True)
                parent_class = elem.parent.get('class') if elem.parent else None
                print(f"wu-value: '{text}' (parent class: {parent_class})")
            
            print("\n" + "="*50)
            
            # Look for specific temperature display
            # Wunderground often uses wu-value wu-value-to for the main temp
            main_temp = soup.find('span', class_='wu-value-to')
            if main_temp:
                print(f"wu-value-to: '{main_temp.get_text(strip=True)}'")
            
            # Try finding the main current observation
            current_section = soup.find('div', class_=lambda c: c and 'current' in c.lower() if c else False)
            if current_section:
                print(f"\nCurrent section found, first 500 chars:")
                print(current_section.get_text()[:500])

asyncio.run(main())
