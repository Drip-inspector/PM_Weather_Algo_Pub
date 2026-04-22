"""Analyze Dallas Feb 18 markets using 2-sigma filter with CORRECT bracket logic."""

import asyncio
import aiohttp
import re
import json

# Dallas calibration from backtest
DALLAS_MAE_C = 0.74
DALLAS_MAE_F = DALLAS_MAE_C * 1.8  # ~1.33F


async def get_clob_prices(yes_token: str, no_token: str, session: aiohttp.ClientSession):
    """Get actual CLOB order book prices."""
    prices = {}
    
    for side, token in [("yes", yes_token), ("no", no_token)]:
        try:
            url = "https://clob.polymarket.com/book"
            async with session.get(url, params={"token_id": token}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    asks = data.get("asks", [])
                    if asks:
                        best_ask = min(float(a["price"]) for a in asks)
                        prices[f"{side}_ask"] = best_ask
        except Exception as e:
            print(f"Error getting {side} price: {e}")
    
    return prices


def parse_bracket(question: str):
    """Parse bracket type and bounds from question text."""
    q = question.lower()
    
    if "or below" in q:
        # "67F or below" -> unbounded lower, max=67
        match = re.search(r'(\d+)', question)
        if match:
            return "LOWER_UNBOUNDED", None, float(match.group(1))
    
    elif "or higher" in q:
        # "82F or higher" -> unbounded upper, min=82
        match = re.search(r'(\d+)', question)
        if match:
            return "UPPER_UNBOUNDED", float(match.group(1)), None
    
    elif "between" in q or re.search(r'\d+\s*-\s*\d+', question):
        # "between 76-77F" -> range, min=76, max=77
        match = re.search(r'(\d+)\s*[-]\s*(\d+)', question)
        if match:
            return "RANGE", float(match.group(1)), float(match.group(2))
    
    return "UNKNOWN", None, None


def calculate_range_probability(forecast: float, sigma: float, bracket_type: str, 
                                 min_temp, max_temp):
    """Calculate probability that temp falls in bracket."""
    from scipy import stats
    
    # Use Student's t-distribution with df=5 for fat tails
    dist = stats.t(df=5, loc=forecast, scale=sigma)
    
    if bracket_type == "LOWER_UNBOUNDED":
        # P(T <= max)
        return dist.cdf(max_temp + 0.5)  # +0.5 for rounding
    
    elif bracket_type == "UPPER_UNBOUNDED":
        # P(T >= min)
        return 1 - dist.cdf(min_temp - 0.5)  # -0.5 for rounding
    
    elif bracket_type == "RANGE":
        # P(min-0.5 <= T <= max+0.5) - accounting for rounding
        return dist.cdf(max_temp + 0.5) - dist.cdf(min_temp - 0.5)
    
    return 0.5


async def fetch_dallas():
    url = "https://gamma-api.polymarket.com/events"
    slug = "highest-temperature-in-dallas-on-february-18-2026"
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url, params={"slug": slug}) as resp:
            data = await resp.json()
            
            if not data:
                print(f"No data for slug: {slug}")
                return
            
            event = data[0]
            print(f"Event: {event.get('title', '')}")
            print()
            
            markets = event.get("markets", [])
            
            # Get forecast from Open-Meteo
            try:
                async with session.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": 32.78,
                        "longitude": -96.80,
                        "daily": "temperature_2m_max",
                        "timezone": "America/Chicago",
                        "forecast_days": 3
                    }
                ) as forecast_resp:
                    forecast_data = await forecast_resp.json()
                    temps = forecast_data.get("daily", {}).get("temperature_2m_max", [])
                    dates = forecast_data.get("daily", {}).get("time", [])
                    
                    feb18_temp = None
                    for d, t in zip(dates, temps):
                        if "02-18" in d:
                            feb18_temp = t
                            break
                    
                    if feb18_temp:
                        forecast_f = feb18_temp * 9/5 + 32
                        print(f"Dallas Feb 18 forecast: {forecast_f:.1f}F ({feb18_temp:.1f}C)")
                    else:
                        forecast_f = 77
                        print(f"Forecast not found, using estimate: {forecast_f}F")
            except Exception as e:
                forecast_f = 77
                print(f"Forecast fetch failed ({e}), using estimate: {forecast_f}F")
            
            print(f"Dallas MAE: {DALLAS_MAE_C}C = {DALLAS_MAE_F:.2f}F")
            print()
            print("=" * 80)
            print("2-SIGMA FILTER ANALYSIS (CORRECT BRACKET LOGIC)")
            print("=" * 80)
            
            for m in markets:
                q = m.get("question", "")
                bracket_type, min_temp, max_temp = parse_bracket(q)
                
                # Get CLOB prices
                clob_ids = m.get("clobTokenIds")
                if clob_ids:
                    try:
                        tokens = json.loads(clob_ids)
                    except:
                        tokens = []
                else:
                    tokens = []
                
                if len(tokens) >= 2:
                    prices = await get_clob_prices(tokens[0].strip(), tokens[1].strip(), session)
                    yes_ask = prices.get("yes_ask")
                    no_ask = prices.get("no_ask")
                else:
                    yes_ask = no_ask = None
                
                # Calculate distance from forecast to bracket
                if bracket_type == "LOWER_UNBOUNDED":
                    # Forecast 77F, bracket "67F or below"
                    # Distance = forecast - max = 77 - 67 = 10F ABOVE
                    distance = forecast_f - max_temp
                    bracket_str = f"<= {max_temp:.0f}F"
                    direction = "above" if distance > 0 else "below"
                    
                elif bracket_type == "UPPER_UNBOUNDED":
                    # Forecast 77F, bracket "82F or higher"
                    # Distance = min - forecast = 82 - 77 = 5F ABOVE forecast
                    distance = min_temp - forecast_f
                    bracket_str = f">= {min_temp:.0f}F"
                    direction = "above forecast" if distance > 0 else "below forecast"
                    
                elif bracket_type == "RANGE":
                    # Forecast 77F, bracket "76-77F"
                    # Distance = min distance to either edge
                    midpoint = (min_temp + max_temp) / 2
                    distance = forecast_f - midpoint
                    bracket_str = f"{min_temp:.0f}-{max_temp:.0f}F"
                    direction = "above mid" if distance > 0 else "below mid"
                else:
                    continue
                
                sigmas = abs(distance) / DALLAS_MAE_F
                
                # Calculate probability
                prob = calculate_range_probability(forecast_f, DALLAS_MAE_F, 
                                                    bracket_type, min_temp, max_temp)
                
                print()
                print(f"Bracket: {bracket_str} ({bracket_type})")
                
                if yes_ask and no_ask:
                    print(f"  CLOB: YES @ ${yes_ask:.2f}, NO @ ${no_ask:.2f}")
                else:
                    print(f"  CLOB: N/A")
                
                print(f"  Forecast {forecast_f:.1f}F is {abs(distance):.1f}F {direction} ({sigmas:.2f} sigma)")
                print(f"  P(bracket) = {prob:.1%}")
                
                # For NO trades, we want brackets where prob is LOW (< ~10%)
                # For YES trades, we want brackets where prob is HIGH (> ~90%)
                
                if prob < 0.10 and sigmas >= 2.0:
                    if no_ask:
                        edge = (1 - prob) - no_ask
                        print(f"  >>> SIGNAL: BUY NO @ ${no_ask:.2f} (P={prob:.1%}, edge={edge:.1%})")
                    else:
                        print(f"  >>> SIGNAL: BUY NO (P={prob:.1%}, no CLOB price)")
                        
                elif prob > 0.90 and sigmas >= 2.0:
                    if yes_ask:
                        edge = prob - yes_ask
                        print(f"  >>> SIGNAL: BUY YES @ ${yes_ask:.2f} (P={prob:.1%}, edge={edge:.1%})")
                    else:
                        print(f"  >>> SIGNAL: BUY YES (P={prob:.1%}, no CLOB price)")
                        
                elif sigmas < 2.0:
                    print(f"  --- NO SIGNAL: only {sigmas:.1f} sigma (need >= 2.0)")
                else:
                    print(f"  --- NO SIGNAL: prob {prob:.1%} in dead zone (need <10% or >90%)")


if __name__ == "__main__":
    asyncio.run(fetch_dallas())
