"""Wunderground-based stop-loss for weather positions.

Monitors live Wunderground temperatures and exits positions when:
1. Current temp is already in/past the bracket (too late, but stop the bleeding)
2. Current temp is approaching the bracket (exit before loss)

This catches forecast errors in real-time using the actual resolution source.
"""

import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Callable, Any
import yaml
from pathlib import Path

from loguru import logger

from ..data.wunderground_live import fetch_current_temp, check_position_vs_current


def load_cities_config() -> Dict:
    """Load cities configuration."""
    config_path = Path(__file__).parent.parent.parent / "config" / "cities.yaml"
    with open(config_path) as f:
        data = yaml.safe_load(f)
    return data.get("cities", {})


async def check_all_positions_vs_wunderground(
    positions: List[Dict],
    buffer_c: float = 1.0,
    alert_callback: Optional[Callable] = None,
    exit_callback: Optional[Callable] = None,
    buffer_func: Optional[Callable] = None,
) -> List[Dict]:
    """Check all positions against Wunderground current temps.
    
    Args:
        positions: List of position dicts with bracket_title, direction, city
        buffer_c: Temperature buffer for early warning (default 1.0C)
        alert_callback: Async function to call when position at risk
        exit_callback: Async function to call to exit position
        buffer_func: Optional function(city) -> buffer_c for time-aware buffers
        
    Returns:
        List of results for each position
    """
    cities_config = load_cities_config()
    results = []
    
    for pos in positions:
        # Get city from position
        city = pos.get('city', '').lower().replace(' ', '_').replace('-', '_')
        
        if city not in cities_config:
            # Try to extract city from bracket_title
            bracket_title = pos.get('bracket_title', '').lower()
            for c in cities_config.keys():
                if c.replace('_', ' ') in bracket_title or c in bracket_title:
                    city = c
                    break
        
        if city not in cities_config:
            logger.warning(f"Could not find city config for position: {pos.get('bracket_title', 'unknown')[:50]}")
            continue
        
        city_config = cities_config[city]
        
        # Use time-aware buffer if function provided, otherwise use static buffer
        pos_buffer = buffer_func(city) if buffer_func else buffer_c
        
        result = await check_position_vs_current(pos, city_config, pos_buffer)
        result['position'] = pos
        result['city'] = city
        result['buffer_used'] = pos_buffer  # Track which buffer was used
        results.append(result)
        
        # Handle alerts/exits
        if result['at_risk']:
            action = result['action']
            
            if action == 'exit_immediately' and exit_callback:
                logger.warning(
                    f"WUNDERGROUND STOP-LOSS TRIGGERED: {pos.get('bracket_title', 'unknown')[:50]}\n"
                    f"   {result['reason']}"
                )
                await exit_callback(pos, result['reason'])
                
            elif action == 'exit_warning' and alert_callback:
                logger.warning(
                    f"WUNDERGROUND WARNING: {pos.get('bracket_title', 'unknown')[:50]}\n"
                    f"   {result['reason']}"
                )
                await alert_callback(pos, result['reason'])
    
    return results


class WundergroundStopLossMonitor:
    """Monitor that periodically checks positions against Wunderground temps."""
    
    def __init__(
        self,
        check_interval_seconds: int = 1800,  # 30 minutes
        buffer_c: float = 1.0,
        auto_exit: bool = False,
    ):
        self.check_interval = check_interval_seconds
        self.buffer_c = buffer_c
        self.auto_exit = auto_exit
        self._running = False
        self._positions_getter: Optional[Callable] = None
        self._alert_callback: Optional[Callable] = None
        self._exit_callback: Optional[Callable] = None
        
    def set_positions_getter(self, getter: Callable):
        """Set function to get current positions."""
        self._positions_getter = getter
        
    def set_alert_callback(self, callback: Callable):
        """Set function to call for alerts."""
        self._alert_callback = callback
        
    def set_exit_callback(self, callback: Callable):
        """Set function to call for exits."""
        self._exit_callback = callback
    
    async def start(self):
        """Start the monitoring loop."""
        self._running = True
        logger.info(
            f"Wunderground stop-loss monitor started "
            f"(interval: {self.check_interval}s, buffer: {self.buffer_c}C, auto_exit: {self.auto_exit})"
        )
        
        while self._running:
            try:
                await self._check_positions()
            except Exception as e:
                logger.error(f"Error in Wunderground stop-loss check: {e}")
            
            await asyncio.sleep(self.check_interval)
    
    def stop(self):
        """Stop the monitoring loop."""
        self._running = False
        logger.info("Wunderground stop-loss monitor stopped")
    
    async def _check_positions(self):
        """Check all positions against current Wunderground temps."""
        if not self._positions_getter:
            logger.warning("No positions getter configured")
            return
        
        positions = await self._positions_getter()
        if not positions:
            logger.debug("No open positions to check")
            return
        
        # Only check positions for TODAY's markets in LOCAL time
        # We need to check each city's local time, so we'll filter per-position
        relevant_positions = []
        
        for pos in positions:
            # Try to extract target date from bracket_title
            bracket = pos.get('bracket_title', '')
            
            # Check if it's for today or tomorrow
            # Patterns: "on February 13", "February 13?"
            import re
            date_match = re.search(r'(?:on\s+)?(\w+)\s+(\d+)', bracket)
            if date_match:
                month_name = date_match.group(1).lower()
                day = int(date_match.group(2))
                
                # Simple month mapping
                months = {
                    'january': 1, 'february': 2, 'march': 3, 'april': 4,
                    'may': 5, 'june': 6, 'july': 7, 'august': 8,
                    'september': 9, 'october': 10, 'november': 11, 'december': 12
                }
                
                if month_name in months:
                    month = months[month_name]
                    try:
                        # Get city's local time using longitude estimate
                        city = pos.get('city', '')
                        city_config = pos.get('city_config', {})
                        lon = city_config.get('lon', 0) if city_config else 0
                        
                        # Estimate timezone offset from longitude: UTC offset ≈ longitude / 15
                        tz_offset_hours = round(lon / 15)
                        local_now = datetime.now(timezone.utc) + timedelta(hours=tz_offset_hours)
                        local_today = local_now.date()
                        
                        target_date = datetime(local_today.year, month, day).date()
                        
                        # ONLY check same-day markets (not tomorrow!)
                        # Tomorrow's positions shouldn't trigger Wunderground stop-loss
                        # because current temp is irrelevant to tomorrow's high
                        if target_date == local_today:
                            relevant_positions.append(pos)
                    except ValueError:
                        pass
        
        if not relevant_positions:
            logger.debug("No positions resolving today/tomorrow to check")
            return
        
        logger.info(f"Checking {len(relevant_positions)} positions against Wunderground...")
        
        exit_cb = self._exit_callback if self.auto_exit else None
        
        results = await check_all_positions_vs_wunderground(
            relevant_positions,
            buffer_c=self.buffer_c,
            alert_callback=self._alert_callback,
            exit_callback=exit_cb,
        )
        
        # Log summary
        at_risk = [r for r in results if r.get('at_risk')]
        if at_risk:
            logger.warning(f"WUNDERGROUND CHECK: {len(at_risk)}/{len(results)} positions AT RISK!")
        else:
            logger.info(f"WUNDERGROUND CHECK: All {len(results)} positions safe")


async def run_manual_check():
    """Run a manual check of all positions (for testing)."""
    from ..core.database import Database
    
    db = Database('data/live_trading.db')
    await db.connect()
    
    positions = await db.get_open_trades_with_tokens()
    
    print("=" * 70)
    print("WUNDERGROUND POSITION CHECK")
    print("=" * 70)
    
    if not positions:
        print("No open positions")
        return
    
    results = await check_all_positions_vs_wunderground(positions, buffer_c=1.5)
    
    for r in results:
        pos = r['position']
        print(f"\n{pos.get('bracket_title', 'unknown')[:60]}")
        print(f"  City: {r.get('city', 'unknown')}")
        print(f"  Wunderground current: {r.get('current_temp', 'N/A')}")
        print(f"  At risk: {r.get('at_risk', False)}")
        print(f"  Reason: {r.get('reason', 'N/A')}")
        print(f"  Action: {r.get('action', 'N/A')}")
    
    await db.close()
