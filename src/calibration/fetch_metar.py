"""Fetch actual temperatures from METAR/ASOS data via Iowa Environmental Mesonet.

This gives us the same data source that Polymarket uses for resolution
(Weather Underground pulls from METAR observations).
"""

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from io import StringIO

import aiohttp
import pandas as pd
import yaml
from loguru import logger


def load_cities() -> Dict[str, Dict]:
    """Load city configurations from cities.yaml."""
    config_path = Path(__file__).parent.parent.parent / "config" / "cities.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return data.get("cities", {})


class METARFetcher:
    """Fetches actual temperatures from METAR/ASOS observations."""

    IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"

    def __init__(self, db_path: str = "data/calibration/calibration.db"):
        """Initialize fetcher.
        
        Args:
            db_path: Path to SQLite database
        """
        self.db_path = Path(db_path)
        self.cities = load_cities()

    async def fetch_metar_data(
        self,
        icao: str,
        start_date: datetime,
        end_date: datetime,
        session: aiohttp.ClientSession,
    ) -> Optional[pd.DataFrame]:
        """Fetch METAR observations for an airport.
        
        Args:
            icao: ICAO airport code (e.g., KLGA, EGLC)
            start_date: Start date
            end_date: End date
            session: aiohttp session
            
        Returns:
            DataFrame with columns [station, valid, tmpf] or None
        """
        # Remove leading 'K' for US airports in query (IEM quirk)
        station = icao[1:] if icao.startswith('K') and len(icao) == 4 else icao
        
        params = {
            "station": station,
            "data": "tmpf",  # Temperature in Fahrenheit
            "year1": start_date.year,
            "month1": start_date.month,
            "day1": start_date.day,
            "year2": end_date.year,
            "month2": end_date.month,
            "day2": end_date.day,
            "tz": "Etc/UTC",
            "format": "onlycomma",
            "missing": "M",
            "direct": "no",
            "report_type": "3",  # METAR only
        }

        try:
            async with session.get(
                self.IEM_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=60)
            ) as resp:
                if resp.status != 200:
                    logger.warning(f"IEM API error for {icao}: {resp.status}")
                    return None

                text = await resp.text()
                
                # Parse CSV
                df = pd.read_csv(StringIO(text))
                
                if df.empty or len(df) < 10:
                    logger.warning(f"Insufficient METAR data for {icao}: {len(df)} rows")
                    return None
                
                return df

        except Exception as e:
            logger.error(f"Error fetching METAR for {icao}: {e}")
            return None

    def _calculate_daily_max(
        self, 
        df: pd.DataFrame, 
        temp_unit: str
    ) -> Dict[str, float]:
        """Calculate daily max temperature from hourly observations.
        
        Args:
            df: DataFrame with columns [station, valid, tmpf]
            temp_unit: 'F' or 'C' for output
            
        Returns:
            Dict of date string -> max temp in Celsius
        """
        # Parse timestamps
        df['valid'] = pd.to_datetime(df['valid'])
        df['date'] = df['valid'].dt.date.astype(str)
        
        # Filter out missing values
        df = df[df['tmpf'] != 'M']
        df['tmpf'] = pd.to_numeric(df['tmpf'], errors='coerce')
        df = df.dropna(subset=['tmpf'])
        
        # Group by date and get max
        daily_max = df.groupby('date')['tmpf'].max()
        
        # Convert to Celsius
        result = {}
        for date, max_f in daily_max.items():
            max_c = (max_f - 32) * 5 / 9
            result[date] = round(max_c, 1)
        
        return result

    def _update_actuals_db(self, city: str, daily_temps: Dict[str, float]):
        """Update actuals in database with METAR data.
        
        Args:
            city: City key
            daily_temps: Dict of date -> temp in Celsius
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        now = datetime.now(timezone.utc).isoformat()
        
        for date, temp_c in daily_temps.items():
            try:
                cursor.execute("""
                    INSERT OR REPLACE INTO actuals 
                    (city, date, actual_temp_c, source, fetched_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (city, date, temp_c, "metar", now))
            except Exception as e:
                logger.debug(f"Error updating actual: {e}")
        
        conn.commit()
        conn.close()
        logger.info(f"Updated {len(daily_temps)} actuals for {city} from METAR")

    async def fetch_city_actuals(
        self,
        city: str,
        days_back: int,
        session: aiohttp.ClientSession,
    ) -> int:
        """Fetch METAR actuals for a city.
        
        Args:
            city: City key from cities.yaml
            days_back: Days of history
            session: aiohttp session
            
        Returns:
            Number of days fetched
        """
        city_config = self.cities.get(city)
        if not city_config:
            logger.warning(f"Unknown city: {city}")
            return 0

        icao = city_config.get("icao")
        if not icao:
            logger.warning(f"No ICAO code for {city}")
            return 0

        temp_unit = city_config.get("temp_unit", "C")

        end_date = datetime.now(timezone.utc) - timedelta(days=1)
        start_date = end_date - timedelta(days=days_back)

        logger.info(f"Fetching METAR data for {city} ({icao})...")
        
        df = await self.fetch_metar_data(icao, start_date, end_date, session)
        
        if df is None or df.empty:
            return 0

        daily_temps = self._calculate_daily_max(df, temp_unit)
        self._update_actuals_db(city, daily_temps)
        
        return len(daily_temps)

    async def fetch_all_cities(
        self,
        days_back: int = 90,
        cities: Optional[List[str]] = None,
    ) -> Dict[str, int]:
        """Fetch METAR actuals for all cities.
        
        Args:
            days_back: Days of history
            cities: Optional list of cities (default: all)
            
        Returns:
            Dict of city -> days fetched
        """
        cities_to_fetch = cities or list(self.cities.keys())
        results = {}

        logger.info(f"Fetching METAR actuals for {len(cities_to_fetch)} cities ({days_back} days)")

        async with aiohttp.ClientSession() as session:
            for city in cities_to_fetch:
                try:
                    count = await self.fetch_city_actuals(city, days_back, session)
                    results[city] = count
                except Exception as e:
                    logger.error(f"Error fetching {city}: {e}")
                    results[city] = 0
                
                # Rate limiting
                await asyncio.sleep(1)

        return results


async def main():
    """Run METAR fetch."""
    import sys
    
    days_back = 90
    cities = None
    
    if len(sys.argv) > 1:
        days_back = int(sys.argv[1])
    if len(sys.argv) > 2:
        cities = sys.argv[2].split(",")
    
    fetcher = METARFetcher()
    
    print(f"Fetching {days_back} days of METAR data...")
    
    results = await fetcher.fetch_all_cities(days_back=days_back, cities=cities)
    
    print("\n=== METAR FETCH COMPLETE ===")
    total = 0
    for city, count in results.items():
        print(f"{city}: {count} days")
        total += count
    
    print(f"\nTotal: {total} daily observations updated")


if __name__ == "__main__":
    asyncio.run(main())
