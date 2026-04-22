"""Forecast Accuracy Data Collector.

Collects and stores forecasts from multiple sources to compare against
actual resolution outcomes. This builds our own accuracy dataset.

Usage:
    collector = AccuracyCollector(db_path="data/accuracy.db")
    await collector.collect_forecasts("new_york", target_date)
    
After resolution:
    await collector.record_resolution("new_york", target_date, actual_high_f)
    
Analysis:
    stats = collector.get_accuracy_stats("new_york", source="ecmwf", lead_days=1)
"""

import asyncio
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import aiohttp

from loguru import logger


class AccuracyCollector:
    """Collects forecast data from multiple sources for accuracy analysis."""
    
    def __init__(self, db_path: str = "data/accuracy.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        """Initialize SQLite database for accuracy tracking."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Store individual forecasts
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS forecasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                target_date TEXT NOT NULL,
                source TEXT NOT NULL,
                collected_at TEXT NOT NULL,
                lead_hours INTEGER NOT NULL,
                forecast_high_c REAL NOT NULL,
                forecast_high_f REAL NOT NULL,
                UNIQUE(city, target_date, source, collected_at)
            )
        """)
        
        # Store actual resolutions (from Wunderground)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS resolutions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                target_date TEXT NOT NULL,
                actual_high_f REAL NOT NULL,
                actual_high_c REAL NOT NULL,
                wunderground_url TEXT,
                recorded_at TEXT NOT NULL,
                UNIQUE(city, target_date)
            )
        """)
        
        # Accuracy metrics (computed)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS accuracy_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                source TEXT NOT NULL,
                lead_hours INTEGER NOT NULL,
                target_date TEXT NOT NULL,
                forecast_high_f REAL NOT NULL,
                actual_high_f REAL NOT NULL,
                error_f REAL NOT NULL,
                abs_error_f REAL NOT NULL,
                UNIQUE(city, source, lead_hours, target_date)
            )
        """)
        
        conn.commit()
        conn.close()
        logger.info(f"Accuracy database initialized: {self.db_path}")
    
    async def collect_forecasts(self, city: str, lat: float, lon: float, 
                                target_date: datetime) -> Dict[str, float]:
        """Collect forecasts from all sources for a target date.
        
        Returns dict of source -> forecast_high_c
        """
        now = datetime.now(timezone.utc)
        lead_hours = int((target_date - now).total_seconds() / 3600)
        collected_at = now.isoformat()
        
        results = {}
        
        # Collect from each source
        sources = [
            ("ecmwf", self._fetch_ecmwf),
            ("gfs_hrrr", self._fetch_gfs_hrrr),
            ("open_meteo_default", self._fetch_open_meteo_default),
        ]
        
        for source_name, fetch_func in sources:
            try:
                temp_c = await fetch_func(lat, lon, target_date)
                if temp_c is not None:
                    temp_f = temp_c * 9/5 + 32
                    results[source_name] = temp_c
                    self._store_forecast(
                        city, target_date, source_name, collected_at,
                        lead_hours, temp_c, temp_f
                    )
                    logger.debug(f"Collected {source_name}: {temp_c:.1f}C ({temp_f:.1f}F)")
            except Exception as e:
                logger.error(f"Failed to collect {source_name}: {e}")
        
        return results
    
    async def _fetch_ecmwf(self, lat: float, lon: float, target_date: datetime) -> Optional[float]:
        """Fetch ECMWF forecast."""
        url = "https://api.open-meteo.com/v1/ecmwf"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "UTC"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])
                
                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    return temps[idx]
        return None
    
    async def _fetch_gfs_hrrr(self, lat: float, lon: float, target_date: datetime) -> Optional[float]:
        """Fetch GFS+HRRR forecast (Open-Meteo GFS endpoint)."""
        url = "https://api.open-meteo.com/v1/gfs"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "UTC"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])
                
                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    return temps[idx]
        return None
    
    async def _fetch_open_meteo_default(self, lat: float, lon: float, target_date: datetime) -> Optional[float]:
        """Fetch Open-Meteo default (auto best model) forecast."""
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max",
            "timezone": "UTC"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                daily = data.get("daily", {})
                dates = daily.get("time", [])
                temps = daily.get("temperature_2m_max", [])
                
                target_str = target_date.strftime("%Y-%m-%d")
                if target_str in dates:
                    idx = dates.index(target_str)
                    return temps[idx]
        return None
    
    def _store_forecast(self, city: str, target_date: datetime, source: str,
                       collected_at: str, lead_hours: int, temp_c: float, temp_f: float):
        """Store a forecast in the database."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                INSERT OR REPLACE INTO forecasts 
                (city, target_date, source, collected_at, lead_hours, forecast_high_c, forecast_high_f)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (city, target_date.strftime("%Y-%m-%d"), source, collected_at, 
                  lead_hours, temp_c, temp_f))
            conn.commit()
        finally:
            conn.close()
    
    def record_resolution(self, city: str, target_date: datetime, 
                         actual_high_f: float, wunderground_url: str = None):
        """Record actual resolution outcome."""
        actual_high_c = (actual_high_f - 32) * 5/9
        recorded_at = datetime.now(timezone.utc).isoformat()
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        try:
            # Store resolution
            cursor.execute("""
                INSERT OR REPLACE INTO resolutions
                (city, target_date, actual_high_f, actual_high_c, wunderground_url, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (city, target_date.strftime("%Y-%m-%d"), actual_high_f, actual_high_c,
                  wunderground_url, recorded_at))
            
            # Compute accuracy metrics for all forecasts for this date
            cursor.execute("""
                SELECT source, lead_hours, forecast_high_f 
                FROM forecasts 
                WHERE city = ? AND target_date = ?
            """, (city, target_date.strftime("%Y-%m-%d")))
            
            for source, lead_hours, forecast_f in cursor.fetchall():
                error_f = forecast_f - actual_high_f
                abs_error_f = abs(error_f)
                
                cursor.execute("""
                    INSERT OR REPLACE INTO accuracy_metrics
                    (city, source, lead_hours, target_date, forecast_high_f, actual_high_f, error_f, abs_error_f)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (city, source, lead_hours, target_date.strftime("%Y-%m-%d"),
                      forecast_f, actual_high_f, error_f, abs_error_f))
            
            conn.commit()
            logger.info(f"Recorded resolution for {city} {target_date.date()}: {actual_high_f}F")
        finally:
            conn.close()
    
    def get_accuracy_stats(self, city: str = None, source: str = None, 
                          lead_hours_max: int = None) -> Dict:
        """Get accuracy statistics.
        
        Returns:
            {
                "count": int,
                "mean_error_f": float (bias - positive = over-forecast),
                "mean_abs_error_f": float (MAE),
                "rmse_f": float,
                "within_1f": float (% of forecasts within 1F),
                "within_2f": float (% within 2F),
                "within_3f": float (% within 3F),
            }
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        query = "SELECT error_f, abs_error_f FROM accuracy_metrics WHERE 1=1"
        params = []
        
        if city:
            query += " AND city = ?"
            params.append(city)
        if source:
            query += " AND source = ?"
            params.append(source)
        if lead_hours_max:
            query += " AND lead_hours <= ?"
            params.append(lead_hours_max)
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return {"count": 0}
        
        errors = [r[0] for r in rows]
        abs_errors = [r[1] for r in rows]
        
        import math
        
        count = len(errors)
        mean_error = sum(errors) / count
        mean_abs_error = sum(abs_errors) / count
        rmse = math.sqrt(sum(e**2 for e in errors) / count)
        
        within_1 = sum(1 for e in abs_errors if e <= 1) / count * 100
        within_2 = sum(1 for e in abs_errors if e <= 2) / count * 100
        within_3 = sum(1 for e in abs_errors if e <= 3) / count * 100
        
        return {
            "count": count,
            "mean_error_f": round(mean_error, 2),
            "mean_abs_error_f": round(mean_abs_error, 2),
            "rmse_f": round(rmse, 2),
            "within_1f_pct": round(within_1, 1),
            "within_2f_pct": round(within_2, 1),
            "within_3f_pct": round(within_3, 1),
        }
    
    def get_source_comparison(self, city: str = None) -> List[Dict]:
        """Compare accuracy across sources."""
        sources = ["ecmwf", "gfs_hrrr", "open_meteo_default"]
        results = []
        
        for source in sources:
            stats = self.get_accuracy_stats(city=city, source=source)
            if stats["count"] > 0:
                stats["source"] = source
                results.append(stats)
        
        # Sort by MAE (best first)
        results.sort(key=lambda x: x.get("mean_abs_error_f", 999))
        return results


# CLI for manual testing
if __name__ == "__main__":
    import sys
    
    async def test():
        collector = AccuracyCollector()
        
        # Test collection for NYC tomorrow
        from datetime import timedelta
        target = datetime.now(timezone.utc) + timedelta(days=1)
        target = target.replace(hour=0, minute=0, second=0, microsecond=0)
        
        print(f"Collecting forecasts for NYC on {target.date()}...")
        results = await collector.collect_forecasts(
            "new_york", 40.7769, -73.8740, target
        )
        
        print("\nResults:")
        for source, temp_c in results.items():
            print(f"  {source}: {temp_c:.1f}C ({temp_c*9/5+32:.1f}F)")
    
    asyncio.run(test())
