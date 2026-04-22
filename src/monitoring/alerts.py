"""Discord webhook notifications."""

import aiohttp
from loguru import logger

from ..core.models import Signal, Trade


async def send_alert(config, message: str, is_live: bool = False):
    """Send alert using webhook from config.
    
    Args:
        config: Config object with discord_webhook setting
        message: Message to send
        is_live: Whether this is a live trading alert (for priority)
    """
    webhook_url = getattr(config, 'discord_webhook', None)
    if not webhook_url:
        webhook_url = config.get('discord_webhook') if hasattr(config, 'get') else None
    if is_live:
        message = f"🔴 LIVE: {message}"
    await send_discord_alert(webhook_url, message)


async def send_discord_alert(webhook_url: str, message: str):
    """Send notification to Discord.

    Args:
        webhook_url: Discord webhook URL
        message: Message to send
    """
    if not webhook_url or webhook_url.startswith("${"):
        logger.debug("Discord webhook not configured, skipping alert")
        return

    try:
        payload = {"content": message}

        async with aiohttp.ClientSession() as session:
            async with session.post(webhook_url, json=payload) as response:
                if response.status != 204:
                    logger.error(f"Discord webhook failed: {response.status}")
                else:
                    logger.debug("Discord alert sent")

    except Exception as e:
        logger.error(f"Failed to send Discord alert: {e}")


def extract_market_info(bracket_title: str) -> tuple:
    """Extract market name and temp range from bracket title.
    
    Args:
        bracket_title: Full bracket title like "Will the highest temperature in New York City be between 28-29°F on February 9?"
    
    Returns:
        (market_name, temp_range) e.g. ("NYC Feb 9", "28-29°F")
    """
    import re
    
    # City name mappings
    city_map = {
        "New York City": "NYC",
        "Buenos Aires": "BA",
        "Los Angeles": "LA",
    }
    
    # Extract city - match everything between "in " and " be "
    city_match = re.search(r'temperature in (.+?) be ', bracket_title)
    city = city_match.group(1).strip() if city_match else "Unknown"
    city = city_map.get(city, city)
    
    # Extract date
    date_match = re.search(r'on (February \d+|January \d+|March \d+)', bracket_title)
    date = date_match.group(1).replace("February ", "Feb ").replace("January ", "Jan ").replace("March ", "Mar ") if date_match else ""
    
    # Extract temp range
    temp_match = re.search(r'(between )?(-?\d+(?:-\d+)?°[FC])', bracket_title)
    if temp_match:
        temp = temp_match.group(2)
    else:
        # Handle "X or below" / "X or higher" formats
        temp_match = re.search(r'be (-?\d+°[FC]) or (below|higher)', bracket_title)
        if temp_match:
            temp = f"{temp_match.group(1)} {temp_match.group(2)}"
        else:
            temp = "?"
    
    market_name = f"{city} {date}".strip()
    return market_name, temp


def format_trade_alert(trade: Trade, signal: Signal) -> str:
    """Format trade alert message in standardized table format.

    Args:
        trade: Trade object
        signal: Signal object

    Returns:
        Formatted message
    """
    market_name, temp = extract_market_info(trade.bracket_title)
    side = "YES" if signal.direction == "BUY_YES" else "NO"
    
    # entry_price is already the correct token price (NO price for BUY_NO, YES price for BUY_YES)
    entry_price = trade.entry_price
    
    # Calculate shares (use stored value if available)
    shares = trade.shares if trade.shares else (trade.quantity / entry_price)
    
    message = f"**🔔 NEW TRADE**\n"
    message += f"```\n"
    message += f"Market              | Temp       | Side | Entry  | Cost   | Edge\n"
    message += f"--------------------|------------|------|--------|--------|--------\n"
    message += f"{market_name:<19} | {temp:<10} | {side:<4} | ${entry_price:.3f} | ${trade.quantity:<6.0f} | {signal.effective_edge:.1%}\n"
    message += f"```\n"
    message += f"Shares: {shares:.1f} | Forecast: {signal.forecast.high_temp_c:.1f}±{signal.forecast.uncertainty_c:.1f}°C"

    return message


def format_position_update(positions: list, closed: list = None) -> str:
    """Format position update message.
    
    Args:
        positions: List of dicts with position info
        closed: Optional list of recently closed positions
    
    Returns:
        Formatted message
    """
    if not positions and not closed:
        return "**📊 No Open Positions**"
    
    message = "**📊 Open Positions**\n"
    message += "```\n"
    message += "Market              | Temp       | Side | Entry  | Current | Cost   | Value   | P&L\n"
    message += "--------------------|------------|------|--------|---------|--------|---------|-------------\n"
    
    total_cost = 0
    total_value = 0
    
    for pos in positions:
        market_name, temp = extract_market_info(pos['bracket_title'])
        side = "YES" if pos['direction'] == "BUY_YES" else "NO"
        
        # entry_price is already correct for the direction (NO price for BUY_NO)
        entry = pos['entry_price']
        # CRITICAL FIX: current_price is ALREADY the correct token price
        # (NO bid for BUY_NO, YES bid for BUY_YES) - set by paper_trade.py
        # DO NOT convert again! YES and NO are independent order books.
        current = pos.get('current_price', pos['entry_price'])
        
        cost = pos.get('entry_cost_usd', pos['quantity'])
        shares = pos.get('shares', cost / entry)
        value = shares * current
        pnl = value - cost
        pnl_pct = (pnl / cost) * 100 if cost > 0 else 0
        
        total_cost += cost
        total_value += value
        
        pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
        pnl_str += f" ({pnl_pct:+.0f}%)"
        
        message += f"{market_name:<19} | {temp:<10} | {side:<4} | ${entry:.3f} | ${current:.3f}  | ${cost:<6.0f} | ${value:<7.2f} | {pnl_str}\n"
    
    message += "```\n"
    
    total_pnl = total_value - total_cost
    message += f"**Total:** Cost ${total_cost:.0f} | Value ${total_value:.2f} | P&L {'+' if total_pnl >= 0 else ''}${total_pnl:.2f}"
    
    return message


def format_resolution_alert(trade: dict, exit_price: float, realized_pnl: float) -> str:
    """Format position resolution alert.
    
    Args:
        trade: Trade dict
        exit_price: Exit price
        realized_pnl: Realized P&L
    
    Returns:
        Formatted message
    """
    market_name, temp = extract_market_info(trade['bracket_title'])
    side = "YES" if trade['direction'] == "BUY_YES" else "NO"
    
    # entry_price is already correct for the direction
    entry = trade['entry_price']
    # exit_price handling depends on context:
    # - For resolved markets: it's 0 or 1 (absolute)
    # - For early exit: it needs conversion if it's YES price
    # For simplicity, assume exit_price is in correct form for the direction
    exit_p = exit_price
    
    result = "✅ WIN" if realized_pnl > 0 else "❌ LOSS"
    pnl_str = f"+${realized_pnl:.2f}" if realized_pnl >= 0 else f"-${abs(realized_pnl):.2f}"
    
    message = f"**{result} - Position Closed**\n"
    message += f"```\n"
    message += f"Market              | Temp       | Side | Entry  | Exit   | Cost   | P&L\n"
    message += f"--------------------|------------|------|--------|--------|--------|--------\n"
    message += f"{market_name:<19} | {temp:<10} | {side:<4} | ${entry:.3f} | ${exit_p:.3f} | ${trade['quantity']:<6.0f} | {pnl_str}\n"
    message += f"```"
    
    return message


def format_shift_alert(city: str, old_forecast: float, new_forecast: float) -> str:
    """Format forecast shift alert.

    Args:
        city: City name
        old_forecast: Previous forecast temperature
        new_forecast: New forecast temperature

    Returns:
        Formatted message
    """
    shift = new_forecast - old_forecast
    message = f"**FORECAST SHIFT DETECTED**\n"
    message += f"City: {city}\n"
    message += f"Old: {old_forecast:.1f}°C\n"
    message += f"New: {new_forecast:.1f}°C\n"
    message += f"Shift: {shift:+.1f}°C"

    return message


def format_error_alert(error: Exception) -> str:
    """Format error alert.

    Args:
        error: Exception object

    Returns:
        Formatted message
    """
    message = f"**ERROR OCCURRED**\n"
    message += f"Type: {type(error).__name__}\n"
    message += f"Message: {str(error)}"

    return message
