"""Daily summary report generation."""

from datetime import datetime, timedelta
from typing import Dict

from loguru import logger

from ..core.database import Database


async def generate_daily_summary(db: Database, date: datetime = None) -> str:
    """Generate end-of-day summary report.

    Args:
        db: Database instance
        date: Date to generate report for (default: today)

    Returns:
        Markdown-formatted report
    """
    if date is None:
        date = datetime.utcnow().date()

    logger.info(f"Generating daily summary for {date}")

    # Get data
    trades = await db.get_trade_history(days=1)

    # Filter for target date
    trades_today = [t for t in trades if datetime.fromisoformat(t["timestamp"]).date() == date]

    # Calculate stats
    total_trades = len(trades_today)
    open_trades = [t for t in trades_today if t["status"] == "open"]
    closed_trades = [t for t in trades_today if t["status"] == "closed"]

    total_pnl = sum(t.get("realized_pnl", 0) for t in closed_trades if t.get("realized_pnl") is not None)

    # Win rate
    winning_trades = [t for t in closed_trades if t.get("realized_pnl", 0) > 0]
    win_rate = len(winning_trades) / len(closed_trades) if closed_trades else 0

    # Forecast accuracy
    accuracy_stats = await db.get_forecast_accuracy_stats()

    # Build report
    report = f"# Daily Summary - {date}\n\n"

    report += f"## Trading Activity\n"
    report += f"- Total trades executed: {total_trades}\n"
    report += f"- Open positions: {len(open_trades)}\n"
    report += f"- Closed positions: {len(closed_trades)}\n"
    report += f"- Win rate: {win_rate:.1%}\n"
    report += f"- Total P&L: ${total_pnl:.2f}\n\n"

    # Top trades
    if closed_trades:
        report += f"## Top Trades\n"
        closed_sorted = sorted(closed_trades, key=lambda t: t.get("realized_pnl", 0), reverse=True)
        for trade in closed_sorted[:5]:
            pnl = trade.get("realized_pnl", 0)
            report += f"- {trade['bracket_title']}: ${pnl:.2f}\n"
        report += "\n"

    # Forecast accuracy
    if accuracy_stats and accuracy_stats["overall"]["count"] > 0:
        report += f"## Forecast Accuracy\n"
        mae = accuracy_stats["overall"]["mae"]
        bias = accuracy_stats["overall"]["bias"]
        count = accuracy_stats["overall"]["count"]
        report += f"- Forecasts validated: {count}\n"
        report += f"- Mean Absolute Error: {mae:.2f}°C\n"
        report += f"- Bias: {bias:+.2f}°C\n\n"

        # By city
        if accuracy_stats["by_city"]:
            report += f"### By City\n"
            for city_stats in accuracy_stats["by_city"]:
                city = city_stats["city"]
                city_mae = city_stats["mae"]
                city_bias = city_stats["bias"]
                report += f"- {city}: MAE={city_mae:.2f}°C, Bias={city_bias:+.2f}°C\n"
            report += "\n"

    logger.info(f"Daily summary generated: {total_trades} trades, ${total_pnl:.2f} P&L")

    return report
