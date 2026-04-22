"""Historical data fetcher for uncertainty calibration.

Fetches historical forecasts and actuals to calibrate uncertainty (sigma)
for each city and lead time.

Key requirements from review:
- Use EXACT airport coordinates from cities.yaml
- Fetch ECMWF and GFS SEPARATELY, then reconstruct ensemble
- Use 90-day rolling window (not 180)
- Actuals should come from Weather Underground/METAR where possible

Uses Open-Meteo Previous Runs API for historical forecasts with lead time offsets.
"""

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import aiohttp
import yaml
from loguru import logger


@dataclass
class ForecastRecord:
    """Single forecast record."""
    city: str
    target_date: str  # YYYY-MM-DD
    lead_days: int  # 1, 2, or 3
    model: str  # 'ecmwf', 'gfs'
    forecast_temp_c: float


@dataclass
class ActualRecord:
    """Single actual temperature record."""
    city: str
    date: str  # YYYY-MM-DD
    actual_temp_c: float
    source: str  # 'open_meteo', 'wunderground', 'metar'


def load_cities() -> Dict[str, Dict]:
    """Load city configurations from cities.yaml."""
    config_path = Path(__file__).parent.parent.parent / "config" / "cities.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return data.get("cities", {})


class CalibrationDataFetcher:
    """Fetches historical forecast and actual data for calibration."""

    # API endpoints
    PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
    HISTORICAL_ACTUAL_URL = "https://archive-api.open-meteo.com/v1/archive"

    def __init__(self, db_path: str = "data/calibration/calibration.db"):
        """Initialize fetcher.
        
        Args:
            db_path: Path to SQLite database for storing fetched data
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.cities = load_cities()
        self._init_db()

    def _init_db(self):
        """Initialize SQLite database schema."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Forecasts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS forecasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                target_date TEXT NOT NULL,
                lead_days INTEGER NOT NULL,
                model TEXT NOT NULL,
                forecast_temp_c REAL NOT NULL,
                fetched_at TEXT NOT NULL,
                UNIQUE(city, target_date, lead_days, model)
            )
        """)

        # Actuals table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS actuals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                date TEXT NOT NULL,
                actual_temp_c REAL NOT NULL,
                source TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                UNIQUE(city, date)
            )
        """)

        # Index for fast queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_forecasts_city_date 
            ON forecasts(city, target_date)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_actuals_city_date 
            ON actuals(city, date)
        """)

        conn.commit()
        conn.close()
        logger.info(f"Calibration database initialized at {self.db_path}")

    async def fetch_forecast_batch(
        self,
        city: str,
        model: str,
        days_back: int,
        session: aiohttp.ClientSession,
    ) -> List[ForecastRecord]:
        """Fetch forecast data for a city using Previous Runs API.
        
        Uses hourly data with _previous_day1/2/3 suffix to get forecasts
        from 1, 2, 3 days before each target date.
        
        Args:
            city: City key from cities.yaml
            model: 'ecmwf_ifs025' or 'gfs_seamless'
            days_back: Days of history to fetch
            session: aiohttp session
            
        Returns:
            List of ForecastRecord objects
        """
        city_config = self.cities.get(city)
        if not city_config:
            logger.warning(f"Unknown city: {city}")
            return []

        lat = city_config["lat"]
        lon = city_config["lon"]

        # Build variable list: get hourly temps with previous day offsets
        variables = [
            "temperature_2m",
            "temperature_2m_previous_day1",
            "temperature_2m_previous_day2",
            "temperature_2m_previous_day3",
        ]

        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(variables),
            "past_days": days_back,
            "forecast_days": 1,
            "models": model,
            "timezone": "UTC",
        }

        try:
            async with session.get(
                self.PREVIOUS_RUNS_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30)
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.warning(f"API error for {city} {model}: {resp.status} - {error_text[:100]}")
                    return []

                data = await resp.json()
                return self._parse_hourly_to_daily_max(city, model, data)

        except Exception as e:
            logger.error(f"Error fetching forecasts for {city} {model}: {e}")
            return []

    def _parse_hourly_to_daily_max(
        self, 
        city: str, 
        model: str, 
        data: Dict
    ) -> List[ForecastRecord]:
        """Parse hourly data and extract daily max temperatures.
        
        For each date, extracts the max temperature from:
        - Current forecast (lead_days=0, but we don't use this)
        - previous_day1 (forecast made 1 day before)
        - previous_day2 (forecast made 2 days before)
        - previous_day3 (forecast made 3 days before)
        """
        records = []
        hourly = data.get("hourly", {})
        
        times = hourly.get("time", [])
        temp_current = hourly.get("temperature_2m", [])
        temp_day1 = hourly.get("temperature_2m_previous_day1", [])
        temp_day2 = hourly.get("temperature_2m_previous_day2", [])
        temp_day3 = hourly.get("temperature_2m_previous_day3", [])

        if not times:
            return []

        # Group by date and find max for each lead time
        date_temps = {}  # date -> {lead_days -> [temps]}
        
        for i, time_str in enumerate(times):
            date = time_str.split("T")[0]
            
            if date not in date_temps:
                date_temps[date] = {1: [], 2: [], 3: []}
            
            # Add temps for each lead time (if available)
            if i < len(temp_day1) and temp_day1[i] is not None:
                date_temps[date][1].append(temp_day1[i])
            if i < len(temp_day2) and temp_day2[i] is not None:
                date_temps[date][2].append(temp_day2[i])
            if i < len(temp_day3) and temp_day3[i] is not None:
                date_temps[date][3].append(temp_day3[i])

        # Convert to records with daily max
        model_short = "ecmwf" if "ecmwf" in model else "gfs"
        
        for date, lead_temps in date_temps.items():
            for lead_days, temps in lead_temps.items():
                if temps:
                    max_temp = max(temps)
                    records.append(ForecastRecord(
                        city=city,
                        target_date=date,
                        lead_days=lead_days,
                        model=model_short,
                        forecast_temp_c=max_temp,
                    ))

        return records

    async def fetch_actuals_batch(
        self,
        city: str,
        start_date: datetime,
        end_date: datetime,
        session: aiohttp.ClientSession,
    ) -> List[ActualRecord]:
        """Fetch actual temperatures for a city over a date range.
        
        Args:
            city: City key from cities.yaml
            start_date: Start of range
            end_date: End of range
            session: aiohttp session
            
        Returns:
            List of ActualRecord objects
        """
        city_config = self.cities.get(city)
        if not city_config:
            return []

        lat = city_config["lat"]
        lon = city_config["lon"]

        params = {
            "latitude": lat,
            "longitude": lon,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "daily": "temperature_2m_max",
            "timezone": "UTC",
        }

        try:
            async with session.get(
                self.HISTORICAL_ACTUAL_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30)
            ) as resp:
                if resp.status != 200:
                    logger.warning(f"Actuals API error for {city}: {resp.status}")
                    return []

                data = await resp.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])

                records = []
                for i, date in enumerate(dates):
                    if i < len(temps) and temps[i] is not None:
                        records.append(ActualRecord(
                            city=city,
                            date=date,
                            actual_temp_c=temps[i],
                            source="open_meteo",
                        ))
                
                return records

        except Exception as e:
            logger.error(f"Error fetching actuals for {city}: {e}")
            return []

    def _save_forecasts(self, records: List[ForecastRecord]):
        """Save forecast records to database."""
        if not records:
            return
            
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        now = datetime.now(timezone.utc).isoformat()
        
        for rec in records:
            try:
                cursor.execute("""
                    INSERT OR REPLACE INTO forecasts 
                    (city, target_date, lead_days, model, forecast_temp_c, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    rec.city,
                    rec.target_date,
                    rec.lead_days,
                    rec.model,
                    rec.forecast_temp_c,
                    now,
                ))
            except Exception as e:
                logger.debug(f"Error saving forecast: {e}")
        
        conn.commit()
        conn.close()

    def _save_actuals(self, records: List[ActualRecord]):
        """Save actual records to database."""
        if not records:
            return
            
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        now = datetime.now(timezone.utc).isoformat()
        
        for rec in records:
            try:
                cursor.execute("""
                    INSERT OR REPLACE INTO actuals 
                    (city, date, actual_temp_c, source, fetched_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    rec.city,
                    rec.date,
                    rec.actual_temp_c,
                    rec.source,
                    now,
                ))
            except Exception as e:
                logger.debug(f"Error saving actual: {e}")
        
        conn.commit()
        conn.close()

    async def fetch_city_data(
        self,
        city: str,
        days_back: int,
        session: aiohttp.ClientSession,
    ) -> Dict[str, int]:
        """Fetch all historical data for a city.
        
        Args:
            city: City key
            days_back: Days of history
            session: aiohttp session
            
        Returns:
            Dict with counts
        """
        stats = {"forecasts": 0, "actuals": 0}

        # Fetch forecasts for both models
        for model in ["ecmwf_ifs025", "gfs_seamless"]:
            logger.debug(f"Fetching {model} forecasts for {city}...")
            records = await self.fetch_forecast_batch(city, model, days_back, session)
            self._save_forecasts(records)
            stats["forecasts"] += len(records)
            await asyncio.sleep(0.5)  # Rate limiting

        # Fetch actuals
        end_date = datetime.now(timezone.utc) - timedelta(days=1)
        start_date = end_date - timedelta(days=days_back)
        
        logger.debug(f"Fetching actuals for {city}...")
        actuals = await self.fetch_actuals_batch(city, start_date, end_date, session)
        self._save_actuals(actuals)
        stats["actuals"] = len(actuals)

        return stats

    async def fetch_all_cities(
        self,
        days_back: int = 90,
        cities: Optional[List[str]] = None,
    ) -> Dict[str, Dict[str, int]]:
        """Fetch historical data for all cities.
        
        Args:
            days_back: Number of days of history to fetch (default 90)
            cities: Optional list of city keys to fetch (default: all)
            
        Returns:
            Dict of city -> stats
        """
        cities_to_fetch = cities or list(self.cities.keys())
        results = {}

        logger.info(f"Fetching {days_back} days of data for {len(cities_to_fetch)} cities")

        async with aiohttp.ClientSession() as session:
            for city in cities_to_fetch:
                logger.info(f"Fetching data for {city}...")
                try:
                    stats = await self.fetch_city_data(city, days_back, session)
                    results[city] = stats
                    logger.info(f"  {city}: {stats['forecasts']} forecasts, {stats['actuals']} actuals")
                except Exception as e:
                    logger.error(f"Error fetching {city}: {e}")
                    results[city] = {"error": str(e)}

                # Pause between cities to be nice to the API
                await asyncio.sleep(1)

        return results

    def get_dataset(self) -> List[Dict]:
        """Get the calibration dataset from DB.
        
        Returns list of records with:
        - city, target_date, lead_days
        - ecmwf_forecast, gfs_forecast, ensemble_forecast
        - actual_temp
        - error (actual - ensemble)
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Query joining forecasts with actuals
        cursor.execute("""
            SELECT 
                f_ecmwf.city,
                f_ecmwf.target_date,
                f_ecmwf.lead_days,
                f_ecmwf.forecast_temp_c as ecmwf_forecast,
                f_gfs.forecast_temp_c as gfs_forecast,
                a.actual_temp_c
            FROM forecasts f_ecmwf
            JOIN forecasts f_gfs ON 
                f_ecmwf.city = f_gfs.city AND
                f_ecmwf.target_date = f_gfs.target_date AND
                f_ecmwf.lead_days = f_gfs.lead_days AND
                f_gfs.model = 'gfs'
            JOIN actuals a ON
                f_ecmwf.city = a.city AND
                f_ecmwf.target_date = a.date
            WHERE f_ecmwf.model = 'ecmwf'
            ORDER BY f_ecmwf.city, f_ecmwf.target_date, f_ecmwf.lead_days
        """)

        results = []
        for row in cursor.fetchall():
            city, target_date, lead_days, ecmwf, gfs, actual = row
            
            # Reconstruct ensemble: ECMWF 60%, GFS 40% (without NWS)
            # This matches our trading bot's weights when NWS is unavailable
            ensemble = ecmwf * 0.6 + gfs * 0.4
            
            results.append({
                "city": city,
                "target_date": target_date,
                "lead_days": lead_days,
                "ecmwf_forecast": ecmwf,
                "gfs_forecast": gfs,
                "ensemble_forecast": ensemble,
                "actual_temp": actual,
                "error": actual - ensemble,
            })

        conn.close()
        return results

    def get_stats(self) -> Dict:
        """Get summary statistics from the database."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM forecasts")
        forecast_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM actuals")
        actual_count = cursor.fetchone()[0]

        cursor.execute("SELECT DISTINCT city FROM forecasts")
        cities = [row[0] for row in cursor.fetchall()]

        cursor.execute("SELECT MIN(target_date), MAX(target_date) FROM forecasts")
        date_range = cursor.fetchone()

        conn.close()

        return {
            "forecast_records": forecast_count,
            "actual_records": actual_count,
            "cities": cities,
            "date_range": date_range,
        }


async def main():
    """Run data fetch."""
    import sys
    
    # Parse args
    days_back = 90
    cities = None
    
    if len(sys.argv) > 1:
        days_back = int(sys.argv[1])
    if len(sys.argv) > 2:
        cities = sys.argv[2].split(",")
    
    fetcher = CalibrationDataFetcher()
    
    print(f"Fetching {days_back} days of data...")
    if cities:
        print(f"Cities: {cities}")
    
    results = await fetcher.fetch_all_cities(days_back=days_back, cities=cities)
    
    print("\n=== FETCH COMPLETE ===")
    total_forecasts = 0
    total_actuals = 0
    for city, stats in results.items():
        if "error" in stats:
            print(f"{city}: ERROR - {stats['error']}")
        else:
            print(f"{city}: {stats['forecasts']} forecasts, {stats['actuals']} actuals")
            total_forecasts += stats.get("forecasts", 0)
            total_actuals += stats.get("actuals", 0)
    
    print(f"\nTotal: {total_forecasts} forecasts, {total_actuals} actuals")
    
    print("\n=== DATABASE STATS ===")
    db_stats = fetcher.get_stats()
    print(f"Forecasts in DB: {db_stats['forecast_records']}")
    print(f"Actuals in DB: {db_stats['actual_records']}")
    print(f"Cities: {db_stats['cities']}")
    print(f"Date range: {db_stats['date_range']}")


if __name__ == "__main__":
    asyncio.run(main())
