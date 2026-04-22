"""Polymarket API integration."""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import aiohttp
import yaml
from loguru import logger

from ..core.models import Market
from .bracket_parser import parse_bracket


# CLOB API for real order book prices
CLOB_HOST = "https://clob.polymarket.com"


# Load city config for temp_unit lookup
def _load_city_config() -> Dict[str, Dict]:
    """Load cities.yaml and return city configs keyed by name variants."""
    config_path = Path(__file__).parent.parent.parent / "config" / "cities.yaml"
    try:
        with open(config_path) as f:
            data = yaml.safe_load(f)
        
        # Build lookup by various name forms
        lookup = {}
        for key, city_data in data.get("cities", {}).items():
            # Key forms: internal key, display name, slug variations
            lookup[key.lower()] = city_data
            lookup[city_data.get("name", "").lower()] = city_data
            # Handle hyphenated versions (e.g., "buenos-aires" -> "buenos_aires")
            lookup[key.replace("_", "-")] = city_data
        return lookup
    except Exception as e:
        logger.warning(f"Could not load cities.yaml: {e}")
        return {}


# Global city config lookup
CITY_CONFIG = _load_city_config()


async def get_clob_best_prices(token_id: str, session: aiohttp.ClientSession) -> Tuple[Optional[float], Optional[float]]:
    """Get best bid and ask from CLOB order book.
    
    Args:
        token_id: The clobTokenId for YES or NO token
        session: aiohttp session to reuse
        
    Returns:
        Tuple of (best_bid, best_ask), None if unavailable
    """
    try:
        url = f"{CLOB_HOST}/book"
        params = {"token_id": token_id}
        
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=5)) as resp:
            if resp.status != 200:
                return None, None
            
            data = await resp.json()
            
            bids = data.get("bids", [])
            asks = data.get("asks", [])
            
            # IMPORTANT: API returns unsorted orders - must find best prices manually
            # Best bid = highest price someone will buy at
            # Best ask = lowest price someone will sell at
            best_bid = max((float(b["price"]) for b in bids), default=None) if bids else None
            best_ask = min((float(a["price"]) for a in asks), default=None) if asks else None
            
            return best_bid, best_ask
            
    except Exception as e:
        logger.debug(f"Failed to get CLOB prices for {token_id[:16]}...: {e}")
        return None, None


async def get_market_resolution(condition_id: str) -> Optional[Dict]:
    """Check if a market is resolved and get winner info.
    
    Args:
        condition_id: The market condition ID (hex string starting with 0x)
        
    Returns:
        Dict with:
            - 'resolved': bool
            - 'yes_won': bool (True if YES won, False if NO won)
            - 'question': str (market question)
        Returns None if lookup fails
    """
    try:
        async with aiohttp.ClientSession() as session:
            url = f"{CLOB_HOST}/markets/{condition_id}"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status != 200:
                    return None
                
                data = await resp.json()
                
                is_closed = data.get('closed', False)
                if not is_closed:
                    return {'resolved': False, 'yes_won': None, 'question': data.get('question', '')}
                
                # Find winner from tokens
                tokens = data.get('tokens', [])
                yes_won = None
                for token in tokens:
                    if token.get('winner', False):
                        yes_won = token.get('outcome', '').lower() == 'yes'
                        break
                
                return {
                    'resolved': True,
                    'yes_won': yes_won,
                    'question': data.get('question', '')
                }
                
    except Exception as e:
        logger.debug(f"Failed to check market resolution for {condition_id}: {e}")
        return None


async def get_resolution_price(condition_id: str, direction: str) -> Optional[float]:
    """Get the resolution price for a position (1.0 for win, 0.0 for loss).
    
    Args:
        condition_id: The market condition ID
        direction: 'BUY_YES' or 'BUY_NO'
        
    Returns:
        1.0 if position won, 0.0 if lost, None if not resolved or error
    """
    resolution = await get_market_resolution(condition_id)
    if not resolution or not resolution.get('resolved'):
        return None
    
    yes_won = resolution.get('yes_won')
    if yes_won is None:
        return None
    
    # Determine if our position won
    if direction == 'BUY_YES':
        return 1.0 if yes_won else 0.0
    else:  # BUY_NO
        return 1.0 if not yes_won else 0.0


async def get_bracket_clob_prices(
    yes_token_id: str, 
    no_token_id: str,
    session: Optional[aiohttp.ClientSession] = None
) -> Dict[str, Optional[float]]:
    """Get CLOB prices for both YES and NO tokens independently.
    
    IMPORTANT: YES and NO are independent order books. Do NOT derive one from the other!
    Markets can be inefficient (YES_ask + NO_ask != 1.0).
    
    Args:
        yes_token_id: Token ID for YES outcome
        no_token_id: Token ID for NO outcome
        session: Optional aiohttp session to reuse
        
    Returns:
        Dict with keys: yes_bid, yes_ask, no_bid, no_ask (values may be None)
    """
    result = {
        "yes_bid": None,
        "yes_ask": None,
        "no_bid": None,
        "no_ask": None,
    }
    
    try:
        close_session = session is None
        if session is None:
            session = aiohttp.ClientSession()
        
        try:
            # Fetch both order books in parallel
            yes_task = get_clob_best_prices(yes_token_id, session)
            no_task = get_clob_best_prices(no_token_id, session)
            
            (yes_bid, yes_ask), (no_bid, no_ask) = await asyncio.gather(yes_task, no_task)
            
            result["yes_bid"] = yes_bid
            result["yes_ask"] = yes_ask
            result["no_bid"] = no_bid
            result["no_ask"] = no_ask
            
        finally:
            if close_session:
                await session.close()
                
    except Exception as e:
        logger.debug(f"Failed to get bracket CLOB prices: {e}")
        
    return result


async def get_positions_current_prices(
    positions: List[Dict],
    bracket_token_map: Dict[str, Dict[str, str]]
) -> Dict[str, Dict[str, Optional[float]]]:
    """Get current CLOB prices for a list of positions.
    
    Args:
        positions: List of position dicts with bracket_id
        bracket_token_map: Map of bracket_id -> {"yes_token_id": ..., "no_token_id": ...}
        
    Returns:
        Dict of bracket_id -> {"yes_bid", "yes_ask", "no_bid", "no_ask"}
    """
    prices = {}
    
    async with aiohttp.ClientSession() as session:
        for pos in positions:
            bracket_id = pos.get("bracket_id") or pos.get("condition_id")
            if not bracket_id or bracket_id not in bracket_token_map:
                continue
                
            tokens = bracket_token_map[bracket_id]
            yes_token = tokens.get("yes_token_id")
            no_token = tokens.get("no_token_id")
            
            if yes_token and no_token:
                prices[bracket_id] = await get_bracket_clob_prices(
                    yes_token, no_token, session
                )
                
    return prices


async def fetch_active_markets(days_ahead: int = 3) -> List[Market]:
    """Fetch active weather markets from Polymarket Gamma API.

    Uses slug-based lookup for known weather market patterns. This is more
    reliable than pagination since weather markets follow predictable naming.

    Args:
        days_ahead: Number of days ahead to check for markets (default 3)

    Returns:
        List of Market objects
    """
    try:
        url = "https://gamma-api.polymarket.com/events"
        markets = []
        
        # Known city slugs for weather markets
        cities = [
            "london", "nyc", "miami", "chicago", "los-angeles",
            "buenos-aires", "seattle", "toronto", "dallas", "atlanta",
            "seoul", "ankara", "wellington", "denver", "boston",
            "phoenix", "san-francisco"
        ]
        
        # Month name mapping
        month_names = {
            1: "january", 2: "february", 3: "march", 4: "april",
            5: "may", 6: "june", 7: "july", 8: "august",
            9: "september", 10: "october", 11: "november", 12: "december"
        }
        
        # Generate slugs for today and next few days
        from datetime import datetime, timedelta
        today = datetime.utcnow()
        
        slugs_to_check = []
        for day_offset in range(days_ahead + 1):
            target_date = today + timedelta(days=day_offset)
            month_name = month_names[target_date.month]
            day = target_date.day
            year = target_date.year
            
            for city in cities:
                # Try with year suffix (current format)
                slug = f"highest-temperature-in-{city}-on-{month_name}-{day}-{year}"
                slugs_to_check.append(slug)
                # Try without year (older format)
                slug_no_year = f"highest-temperature-in-{city}-on-{month_name}-{day}"
                slugs_to_check.append(slug_no_year)
        
        logger.debug(f"Checking {len(slugs_to_check)} potential weather market slugs")
        
        async with aiohttp.ClientSession() as session:
            for slug in slugs_to_check:
                try:
                    params = {"slug": slug}
                    async with session.get(url, params=params) as response:
                        if response.status != 200:
                            continue
                        
                        data = await response.json()
                        
                        # API returns a list when using slug param
                        if not data or not isinstance(data, list):
                            continue
                        
                        for event in data:
                            # Skip closed/inactive markets
                            if event.get("closed", True) or not event.get("active", False):
                                continue
                            
                            try:
                                market = parse_market_response(event)
                                if market:
                                    # Avoid duplicates
                                    if not any(m.market_id == market.market_id for m in markets):
                                        markets.append(market)
                                        logger.debug(f"Found weather market: {event.get('title', '')}")
                            except Exception as e:
                                logger.debug(f"Failed to parse market {slug}: {e}")
                                continue
                                
                except Exception as e:
                    logger.debug(f"Error fetching slug {slug}: {e}")
                    continue

        logger.info(f"Fetched {len(markets)} active weather markets")
        
        # Fetch CLOB prices for accurate edge calculation
        markets = await update_markets_with_clob_prices(markets)
        
        return markets

    except Exception as e:
        logger.error(f"Failed to fetch markets: {e}")
        return []


async def update_markets_with_clob_prices(markets: List[Market]) -> List[Market]:
    """Update all brackets with actual CLOB order book prices.
    
    CRITICAL: YES and NO are independent order books. Do NOT derive one from the other.
    YES and NO prices do NOT sum to 1.0 due to spreads.
    
    Example from live market:
        YES ask: $0.37, NO ask: $0.81, Sum: $1.18 (spread = $0.18)
    
    Args:
        markets: List of markets with brackets
        
    Returns:
        Same markets with updated CLOB prices
    """
    if not markets:
        return markets
    
    logger.info("Fetching CLOB prices for accurate edge calculation...")
    
    async with aiohttp.ClientSession() as session:
        for market in markets:
            for bracket in market.brackets:
                # Get YES token bid/ask (bid = sell price, ask = buy price)
                if bracket.yes_token_id:
                    yes_bid, yes_ask = await get_clob_best_prices(bracket.yes_token_id, session)
                    bracket.yes_ask = yes_ask
                    bracket.yes_bid = yes_bid
                
                # Get NO token bid/ask (INDEPENDENT from YES!)
                if bracket.no_token_id:
                    no_bid, no_ask = await get_clob_best_prices(bracket.no_token_id, session)
                    bracket.no_ask = no_ask
                    bracket.no_bid = no_bid
                
                # Log spread info
                if bracket.yes_ask and bracket.no_ask:
                    spread = bracket.yes_ask + bracket.no_ask - 1.0
                    if spread > 0.10:  # More than 10% spread
                        logger.debug(
                            f"{bracket.title[:40]}: YES ask={bracket.yes_ask:.2f}, "
                            f"NO ask={bracket.no_ask:.2f}, spread={spread:.2f}"
                        )
    
    logger.info("CLOB prices updated")
    return markets


def parse_market_response(event_data: Dict) -> Optional[Market]:
    """Parse Polymarket API response into Market object.

    Args:
        event_data: Event data from Gamma API

    Returns:
        Market object or None if parsing failed
    """
    try:
        # Extract basic info
        market_id = event_data.get("id")
        title = event_data.get("title", "")

        # Parse city from title
        city = extract_city_from_title(title)
        if not city:
            logger.warning(f"Could not extract city from title: {title}")
            return None
        
        # Look up city's temp_unit from config
        city_config = CITY_CONFIG.get(city.lower().replace(" ", "_").replace("-", "_"), {})
        city_temp_unit = city_config.get("temp_unit")  # 'F' for US, 'C' for others

        # Parse target date from title or description
        target_date = extract_target_date(event_data)
        if not target_date:
            logger.warning(f"Could not extract target date from market: {title}")
            return None

        # Extract close time
        close_time_str = event_data.get("endDate")
        close_time = datetime.fromisoformat(close_time_str.replace("Z", "+00:00")) if close_time_str else None

        # Parse brackets
        brackets = []
        markets_data = event_data.get("markets", [])

        for market_data in markets_data:
            bracket_title = market_data.get("question", "")
            bracket_id = market_data.get("id", "")

            # Get YES price (asking price)
            # outcomePrices may be a JSON string or a list
            outcome_prices_raw = market_data.get("outcomePrices", [])
            if isinstance(outcome_prices_raw, str):
                import json
                try:
                    outcome_prices = json.loads(outcome_prices_raw)
                except:
                    outcome_prices = []
            else:
                outcome_prices = outcome_prices_raw
            
            yes_price = None
            if len(outcome_prices) >= 1:
                yes_price = float(outcome_prices[0])

            # Get token IDs for live trading
            # clobTokenIds: [YES_token_id, NO_token_id]
            clob_token_ids_raw = market_data.get("clobTokenIds", [])
            if isinstance(clob_token_ids_raw, str):
                import json
                try:
                    clob_token_ids = json.loads(clob_token_ids_raw)
                except:
                    clob_token_ids = []
            else:
                clob_token_ids = clob_token_ids_raw
            
            yes_token_id = clob_token_ids[0] if len(clob_token_ids) >= 1 else None
            no_token_id = clob_token_ids[1] if len(clob_token_ids) >= 2 else None

            try:
                bracket = parse_bracket(bracket_title, bracket_id, yes_price, 
                                        temp_unit_override=city_temp_unit)
                # Add token IDs to bracket
                bracket.yes_token_id = yes_token_id
                bracket.no_token_id = no_token_id
                brackets.append(bracket)
            except Exception as e:
                logger.warning(f"Failed to parse bracket '{bracket_title}': {e}")
                continue

        if not brackets:
            logger.warning(f"No valid brackets found for market: {title}")
            return None

        # Calculate total liquidity
        def parse_liquidity(val):
            if isinstance(val, (int, float)):
                return float(val)
            if isinstance(val, str):
                try:
                    return float(val)
                except:
                    return 0
            return 0
        
        liquidity = sum(parse_liquidity(m.get("liquidity", 0)) for m in markets_data)

        market = Market(
            market_id=market_id,
            title=title,
            city=city,
            target_date=target_date,
            brackets=brackets,
            close_time=close_time,
            liquidity=liquidity
        )

        return market

    except Exception as e:
        logger.error(f"Failed to parse market response: {e}")
        return None


def extract_city_from_title(title: str) -> Optional[str]:
    """Extract city name from market title.

    Args:
        title: Market title

    Returns:
        City name (lowercase) or None
    """
    title_lower = title.lower()

    # City name mappings with common abbreviations
    city_mappings = {
        "london": ["london"],
        "new_york": ["new york", "nyc", "ny "],
        "miami": ["miami"],
        "chicago": ["chicago"],
        "buenos_aires": ["buenos aires", "buenos_aires"],
        "los_angeles": ["los angeles", "la ", "lax"],
        "seattle": ["seattle"],
        "toronto": ["toronto"],
        "dallas": ["dallas"],
        "atlanta": ["atlanta"],
        "seoul": ["seoul"],
        "ankara": ["ankara"],
        "wellington": ["wellington"],
        "denver": ["denver"],
        "boston": ["boston"],
        "phoenix": ["phoenix"],
        "san_francisco": ["san francisco", "sf "],
    }

    for city_key, variants in city_mappings.items():
        for variant in variants:
            if variant in title_lower:
                return city_key

    return None


def extract_target_date(event_data: Dict) -> Optional[datetime]:
    """Extract target date from market data.

    Args:
        event_data: Event data from API

    Returns:
        Target datetime or None
    """
    # Try to parse from title or description
    title = event_data.get("title", "")
    description = event_data.get("description", "")

    # Look for date patterns
    import re

    # Pattern: "January 15, 2026" or "15 January 2026"
    date_patterns = [
        r'(\w+)\s+(\d{1,2}),?\s+(\d{4})',  # Month Day, Year
        r'(\d{1,2})\s+(\w+)\s+(\d{4})',     # Day Month Year
    ]

    text = title + " " + description

    for pattern in date_patterns:
        match = re.search(pattern, text)
        if match:
            try:
                # Parse the date
                from dateutil import parser as date_parser
                date_str = match.group(0)
                target_date = date_parser.parse(date_str)
                return target_date
            except:
                continue

    # Fallback: try end date
    end_date_str = event_data.get("endDate")
    if end_date_str:
        try:
            return datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
        except:
            pass

    return None


async def get_market_prices(market_id: str) -> Dict[str, float]:
    """Get current YES prices for all brackets in a market.

    Args:
        market_id: Market ID

    Returns:
        Dict of bracket_id -> YES price
    """
    try:
        url = f"https://gamma-api.polymarket.com/events/{market_id}"

        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    logger.error(f"Failed to fetch market prices: {response.status}")
                    return {}

                data = await response.json()
                prices = {}

                for market_data in data.get("markets", []):
                    bracket_id = market_data.get("id", "")
                    outcome_prices = market_data.get("outcomePrices", [])

                    # Handle case where outcomePrices is a JSON string instead of list
                    if isinstance(outcome_prices, str):
                        try:
                            import json
                            outcome_prices = json.loads(outcome_prices)
                        except json.JSONDecodeError:
                            continue

                    if outcome_prices and len(outcome_prices) >= 1:
                        try:
                            prices[bracket_id] = float(outcome_prices[0])
                        except (ValueError, TypeError):
                            continue

                return prices

    except Exception as e:
        logger.error(f"Failed to fetch market prices: {e}")
        return {}
