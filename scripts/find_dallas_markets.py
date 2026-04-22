"""Find Dallas markets."""

import asyncio
import aiohttp
from datetime import datetime, timedelta

async def find_dallas():
    url = "https://gamma-api.polymarket.com/events"
    
    today = datetime.utcnow()
    month_names = {
        1: "january", 2: "february", 3: "march", 4: "april",
        5: "may", 6: "june", 7: "july", 8: "august",
        9: "september", 10: "october", 11: "november", 12: "december"
    }
    
    async with aiohttp.ClientSession() as session:
        for offset in range(-2, 5):  # Check past 2 days and next 5
            target = today + timedelta(days=offset)
            day = target.day
            month = month_names[target.month]
            year = target.year
            
            slug = f"highest-temperature-in-dallas-on-{month}-{day}-{year}"
            
            async with session.get(url, params={"slug": slug}) as resp:
                data = await resp.json()
                if data:
                    event = data[0]
                    active = event.get("active")
                    closed = event.get("closed")
                    markets = event.get("markets", [])
                    print(f"FOUND: {slug}")
                    print(f"  Active={active}, Closed={closed}, Brackets={len(markets)}")
                else:
                    print(f"Not found: {month}-{day}")

if __name__ == "__main__":
    asyncio.run(find_dallas())
