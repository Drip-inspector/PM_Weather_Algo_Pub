"""
Redeem resolved positions on Polymarket.
When you win a NO bet, the NO tokens become redeemable for $1 each.
"""
import asyncio
from src.execution.polymarket_client import PolymarketClient

async def main():
    client = PolymarketClient()
    
    print("=== CHECKING REDEEMABLE POSITIONS ===\n")
    
    # Our Feb 12 positions that should have resolved
    positions = {
        'Toronto -2C Feb 12': {
            'token_id': '40493458494401355045186060550211818867549971632050739682882482895097665450673',
            'shares': 6.17,
            'entry': 0.83,
        },
        'Dallas 76-77F Feb 12': {
            'token_id': '28720669029739307941290024149637077798733020464153964853433264855366156307024',
            'shares': 6.41,
            'entry': 0.80,
        },
        'Dallas 78-79F Feb 12': {
            'token_id': '41092080460898749474843710214391770016505636209462268418779192611700188620810',
            'shares': 6.17,
            'entry': 0.83,
        },
    }
    
    print(f"USDC Balance before: ${await client.get_usdc_balance():.2f}")
    
    for name, pos in positions.items():
        balance = await client.get_token_balance(pos['token_id'])
        if balance > 0:
            potential_payout = balance  # $1 per share if won
            cost = pos['entry'] * balance
            potential_profit = potential_payout - cost
            print(f"\n{name}:")
            print(f"  Shares: {balance:.2f}")
            print(f"  Entry cost: ${cost:.2f}")
            print(f"  Potential payout (if won): ${potential_payout:.2f}")
            print(f"  Potential profit: ${potential_profit:.2f}")
        else:
            print(f"\n{name}: No tokens (already redeemed or lost)")
    
    print("\n" + "="*50)
    print("To redeem, go to: https://polymarket.com/portfolio")
    print("Or use the Polymarket API's redeem endpoint")

asyncio.run(main())
