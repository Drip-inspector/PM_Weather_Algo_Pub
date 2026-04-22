"""Check all positions against current forecasts."""
import asyncio
import sqlite3
from datetime import datetime, timezone
from scipy import stats
import re

def parse_bracket(title):
    """Parse bracket title to extract city, date, and temperature range."""
    title_lower = title.lower()
    
    # Extract city
    city_map = {
        'new york city': 'new_york',
        'nyc': 'new_york',
        'dallas': 'dallas',
        'toronto': 'toronto',
        'seoul': 'seoul',
        'chicago': 'chicago',
        'miami': 'miami',
        'london': 'london',
        'seattle': 'seattle',
        'atlanta': 'atlanta',
        'los angeles': 'los_angeles',
        'buenos aires': 'buenos_aires',
        'ankara': 'ankara',
        'wellington': 'wellington',
    }
    
    city = None
    for name, key in city_map.items():
        if name in title_lower:
            city = key
            break
    
    # Extract date
    months = {'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
              'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12}
    
    date = None
    for month_name, month_num in months.items():
        match = re.search(rf'{month_name}\s+(\d+)', title_lower)
        if match:
            day = int(match.group(1))
            date = datetime(2026, month_num, day, tzinfo=timezone.utc)
            break
    
    # Extract temperature range
    bracket_low_c = None
    bracket_high_c = None
    bracket_type = None  # 'range', 'or_higher', 'or_lower', 'exact'
    
    # Range pattern: "between X-Y°F" or "between X-Y°C"
    range_match = re.search(r'between\s+(\d+)-(\d+)°([fc])', title_lower)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        unit = range_match.group(3)
        if unit == 'f':
            bracket_low_c = (low - 32) * 5/9
            bracket_high_c = (high - 32) * 5/9
        else:
            bracket_low_c = low
            bracket_high_c = high
        bracket_type = 'range'
    
    # "X or higher" pattern
    if not bracket_type:
        higher_match = re.search(r'be\s+(-?\d+)°([fc])\s+or\s+higher', title_lower)
        if higher_match:
            temp = float(higher_match.group(1))
            unit = higher_match.group(2)
            if unit == 'f':
                bracket_low_c = (temp - 32) * 5/9
            else:
                bracket_low_c = temp
            bracket_high_c = 100  # effectively infinity
            bracket_type = 'or_higher'
    
    # "X or lower" pattern
    if not bracket_type:
        lower_match = re.search(r'be\s+(-?\d+)°([fc])\s+or\s+lower', title_lower)
        if lower_match:
            temp = float(lower_match.group(1))
            unit = lower_match.group(2)
            if unit == 'f':
                bracket_high_c = (temp - 32) * 5/9
            else:
                bracket_high_c = temp
            bracket_low_c = -100  # effectively -infinity
            bracket_type = 'or_lower'
    
    # Single value: "be X°C" or "be X°F"
    if not bracket_type:
        single_match = re.search(r'be\s+(-?\d+)°([fc])\s', title_lower)
        if single_match:
            temp = float(single_match.group(1))
            unit = single_match.group(2)
            if unit == 'f':
                temp_c = (temp - 32) * 5/9
            else:
                temp_c = temp
            bracket_low_c = temp_c - 0.5
            bracket_high_c = temp_c + 0.5
            bracket_type = 'exact'
    
    return city, date, bracket_low_c, bracket_high_c, bracket_type

async def analyze_all():
    from src.data import weather_api
    from src.core.config import Config
    
    config = Config()
    cities = config.get_all_cities()
    weights = config.get('weather.ensemble_weights', {'ecmwf': 0.5, 'gfs': 0.3, 'nws': 0.2})
    
    # Get all open positions
    conn = sqlite3.connect('data/live_trading.db')
    c = conn.cursor()
    c.execute('''
        SELECT bracket_title, direction, entry_price, quantity, timestamp
        FROM trades WHERE status = 'open'
        ORDER BY timestamp
    ''')
    positions = c.fetchall()
    conn.close()
    
    print('=' * 80)
    print('PORTFOLIO ANALYSIS - ALL POSITIONS VS FORECASTS')
    print('=' * 80)
    print(f'Total positions: {len(positions)}')
    print()
    
    results = []
    
    for title, direction, entry_price, quantity, timestamp in positions:
        city, date, bracket_low_c, bracket_high_c, bracket_type = parse_bracket(title)
        
        if not city or not date or bracket_low_c is None:
            print(f'PARSE ERROR: {title}')
            continue
        
        # Get forecast
        city_config = cities.get(city)
        if not city_config:
            print(f'UNKNOWN CITY: {city}')
            continue
        
        try:
            forecast = await weather_api.get_forecast(
                city, city_config, date,
                weights, 1.5, 2.5
            )
        except Exception as e:
            print(f'FORECAST ERROR for {city}: {e}')
            continue
        
        mean = forecast.high_temp_c
        sigma = forecast.uncertainty_c
        
        # Calculate probability based on bracket type
        if bracket_type == 'or_higher':
            p_in_bracket = 1 - stats.norm.cdf(bracket_low_c, loc=mean, scale=sigma)
        elif bracket_type == 'or_lower':
            p_in_bracket = stats.norm.cdf(bracket_high_c, loc=mean, scale=sigma)
        else:
            p_in_bracket = stats.norm.cdf(bracket_high_c, loc=mean, scale=sigma) - stats.norm.cdf(bracket_low_c, loc=mean, scale=sigma)
        
        # For NO bets, we win when OUTSIDE bracket
        if 'NO' in direction:
            win_prob = 1 - p_in_bracket
        else:
            win_prob = p_in_bracket
        
        # Determine status
        if win_prob > 0.75:
            status = 'STRONG'
        elif win_prob > 0.50:
            status = 'GOOD'
        elif win_prob > 0.25:
            status = 'MARGINAL'
        else:
            status = 'EXIT'
        
        results.append({
            'title': title,
            'direction': direction,
            'entry': entry_price,
            'size': quantity,
            'city': city,
            'date': date.strftime('%b %d'),
            'forecast': mean,
            'sigma': sigma,
            'bracket_low': bracket_low_c,
            'bracket_high': bracket_high_c,
            'bracket_type': bracket_type,
            'p_bracket': p_in_bracket,
            'win_prob': win_prob,
            'status': status,
        })
    
    # Print results
    print(f"{'City':<12} | {'Date':<6} | {'Bracket':<20} | {'Forecast':<12} | {'P(Win)':<8} | Status")
    print('-' * 85)
    
    for r in results:
        # Format bracket
        if r['bracket_type'] == 'or_higher':
            bracket_str = f">={r['bracket_low']:.0f}C"
        elif r['bracket_type'] == 'or_lower':
            bracket_str = f"<={r['bracket_high']:.0f}C"
        else:
            # Convert back to F for display if original was F
            low_f = r['bracket_low'] * 9/5 + 32
            high_f = r['bracket_high'] * 9/5 + 32
            if abs(low_f - round(low_f)) < 0.1:  # Likely was in F
                bracket_str = f"{low_f:.0f}-{high_f:.0f}F"
            else:
                bracket_str = f"{r['bracket_low']:.0f}-{r['bracket_high']:.0f}C"
        
        forecast_str = f"{r['forecast']:.1f}C +/-{r['sigma']:.1f}"
        
        print(f"{r['city']:<12} | {r['date']:<6} | NO {bracket_str:<17} | {forecast_str:<12} | {r['win_prob']:>6.1%} | {r['status']}")
    
    print()
    print('=' * 80)
    print('SUMMARY')
    print('=' * 80)
    
    strong = sum(1 for r in results if 'STRONG' in r['status'])
    good = sum(1 for r in results if 'GOOD' in r['status'])
    marginal = sum(1 for r in results if 'MARGINAL' in r['status'])
    exit_needed = sum(1 for r in results if 'EXIT' in r['status'])
    
    print(f'✅ STRONG (>75%): {strong}')
    print(f'✅ GOOD (50-75%): {good}')
    print(f'⚠️ MARGINAL (25-50%): {marginal}')
    print(f'🛑 EXIT (<25%): {exit_needed}')
    
    if exit_needed > 0:
        print()
        print('POSITIONS TO EXIT:')
        for r in results:
            if 'EXIT' in r['status']:
                print(f'  - {r["city"]} {r["date"]}: P(Win)={r["win_prob"]:.1%}')

asyncio.run(analyze_all())
