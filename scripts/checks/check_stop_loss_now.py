"""Manual stop-loss check for NYC 46-47F position."""
import asyncio
import sys
sys.path.insert(0, '.')

from src.core.config import Config
from src.strategy import forecast_stop_loss

async def main():
    config = Config()
    
    # NYC 46-47F position data
    pos = {
        "bracket_title": "Will the highest temperature in New York City be between 46-47°F on February 14?",
        "direction": "BUY_NO",
    }
    
    print("Checking NYC 46-47F position...")
    print(f"Bracket: {pos['bracket_title']}")
    print(f"Direction: {pos['direction']}")
    print(f"Threshold: {config.get('live.stop_loss_prob_threshold', 0.25)}")
    print()
    
    should_exit, prob, reason = await forecast_stop_loss.check_position_stop_loss(
        pos, config, config.get('live.stop_loss_prob_threshold', 0.25)
    )
    
    print(f"Should exit: {should_exit}")
    print(f"Probability: {prob*100:.1f}%")
    print(f"Reason: {reason}")

if __name__ == "__main__":
    asyncio.run(main())
