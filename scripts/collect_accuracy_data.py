#!/usr/bin/env python3
"""Daily accuracy data collection script.

Run this daily to collect forecasts from all sources for comparison.
After positions resolve, run with --record-resolution to log actual values.

Usage:
    # Collect forecasts for tomorrow:
    python collect_accuracy_data.py
    
    # Record a resolution:
    python collect_accuracy_data.py --record-resolution new_york 2026-02-14 47
"""

import asyncio
import argparse
from datetime import datetime, timezone, timedelta
import sys
sys.path.insert(0, '.')

from src.accuracy.collector import AccuracyCollector
from src.core.config import Config


# Cities to track
CITIES = {
    "new_york": {"lat": 40.7769, "lon": -73.8740},
    "dallas": {"lat": 32.8471, "lon": -96.8518},
    "atlanta": {"lat": 33.6407, "lon": -84.4277},
    "chicago": {"lat": 41.9742, "lon": -87.9073},
    "toronto": {"lat": 43.6777, "lon": -79.6248},
    "miami": {"lat": 25.7959, "lon": -80.2870},
    "seattle": {"lat": 47.4502, "lon": -122.3088},
    "los_angeles": {"lat": 33.9425, "lon": -118.4081},
}


async def collect_all_forecasts(collector: AccuracyCollector, target_date: datetime):
    """Collect forecasts for all cities."""
    print(f"Collecting forecasts for {target_date.date()}...\n")
    
    for city, coords in CITIES.items():
        results = await collector.collect_forecasts(
            city, coords["lat"], coords["lon"], target_date
        )
        
        print(f"{city.upper()}:")
        for source, temp_c in results.items():
            temp_f = temp_c * 9/5 + 32
            print(f"  {source:20} {temp_c:5.1f}°C  ({temp_f:5.1f}°F)")
        print()


def record_resolution(collector: AccuracyCollector, city: str, 
                     date_str: str, actual_high_f: float):
    """Record an actual resolution."""
    target_date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    
    collector.record_resolution(city, target_date, actual_high_f)
    print(f"Recorded: {city} {date_str} = {actual_high_f}°F")
    
    # Show accuracy stats
    stats = collector.get_accuracy_stats(city=city)
    if stats["count"] > 0:
        print(f"\n{city} accuracy stats ({stats['count']} samples):")
        print(f"  MAE: {stats['mean_abs_error_f']:.1f}°F")
        print(f"  Bias: {stats['mean_error_f']:+.1f}°F")
        print(f"  Within 1°F: {stats['within_1f_pct']:.1f}%")
        print(f"  Within 2°F: {stats['within_2f_pct']:.1f}%")
        print(f"  Within 3°F: {stats['within_3f_pct']:.1f}%")


def show_stats(collector: AccuracyCollector):
    """Show accuracy comparison across sources."""
    print("=" * 60)
    print("SOURCE ACCURACY COMPARISON")
    print("=" * 60)
    
    results = collector.get_source_comparison()
    
    if not results:
        print("No data yet. Collect forecasts and record resolutions first.")
        return
    
    print(f"\n{'Source':<25} {'Count':>6} {'MAE':>8} {'Bias':>8} {'<2°F':>8}")
    print("-" * 60)
    
    for r in results:
        print(f"{r['source']:<25} {r['count']:>6} {r['mean_abs_error_f']:>7.1f}°F "
              f"{r['mean_error_f']:>+7.1f}°F {r['within_2f_pct']:>7.1f}%")


def main():
    parser = argparse.ArgumentParser(description="Collect forecast accuracy data")
    parser.add_argument("--record-resolution", nargs=3, 
                       metavar=("CITY", "DATE", "ACTUAL_F"),
                       help="Record resolution: city YYYY-MM-DD actual_high_f")
    parser.add_argument("--stats", action="store_true",
                       help="Show accuracy statistics")
    parser.add_argument("--days-ahead", type=int, default=1,
                       help="Days ahead to collect (default: 1)")
    
    args = parser.parse_args()
    
    collector = AccuracyCollector("data/accuracy.db")
    
    if args.record_resolution:
        city, date_str, actual_f = args.record_resolution
        record_resolution(collector, city, date_str, float(actual_f))
    elif args.stats:
        show_stats(collector)
    else:
        # Default: collect forecasts for tomorrow
        target = datetime.now(timezone.utc) + timedelta(days=args.days_ahead)
        target = target.replace(hour=0, minute=0, second=0, microsecond=0)
        asyncio.run(collect_all_forecasts(collector, target))


if __name__ == "__main__":
    main()
