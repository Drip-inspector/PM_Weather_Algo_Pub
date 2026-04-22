"""Manual stop-loss check for Toronto Feb 17."""
import asyncio
from src.core.config import Config
from src.core.database import Database
from src.strategy.forecast_stop_loss import check_position_stop_loss

async def check_toronto():
    config = Config()
    db = Database('data/live_trading.db')
    
    # Get open trades
    trades = await db.get_open_trades_with_tokens()
    
    print(f"Found {len(trades)} open trades in DB")
    
    for trade in trades:
        title = trade.get('bracket_title', '')[:50]
        print(f"\nChecking: {title}...")
        
        should_exit, prob, reason = await check_position_stop_loss(
            trade, config, exit_threshold=0.20
        )
        
        if should_exit:
            print(f"  >> SHOULD EXIT! P={prob:.1%}")
            print(f"  >> Reason: {reason[:100] if reason else 'N/A'}")
        else:
            print(f"  OK - P={prob:.1%} (below 20% threshold)")
    
    # db.close() if needed

asyncio.run(check_toronto())
