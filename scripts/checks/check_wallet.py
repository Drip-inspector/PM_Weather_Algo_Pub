import asyncio
from src.execution.polymarket_client import PolymarketClient

async def main():
    client = PolymarketClient()
    
    # Get USDC balance
    balance = await client.get_usdc_balance()
    print(f'USDC Balance: ${balance:.2f}')
    
    # Check conditional token holdings for our positions
    print('\nChecking token balances for live positions...')
    
    # Our live positions from DB
    tokens = {
        'Toronto -2C Feb 12': '40493458494401355045186060550211818867549971632050739682882482895097665450673',
        'Dallas 76-77F Feb 12': '28720669029739307941290024149637077798733020464153964853433264855366156307024',
        'Dallas 78-79F Feb 12': '41092080460898749474843710214391770016505636209462268418779192611700188620810',
        'Toronto 2C Feb 13': '55246453405543378328875023162403348167553519021061615583598975469281439700108',
        'Toronto 0C Feb 13': '90887752002215992900699115811327800127783468839853027031678381049010443770292',
        'NYC 42-43F Feb 14': '2470319204574165825073172935357288920810798716495985852406991418542642385586',
        'Seoul >=9C Feb 13': '32527103615201149291480207150096995448348937705501224615278033963841036324770',
        'NYC 46-47F Feb 14': '113737740118983182106139981884588955473587886539835157968879069162184025158519',
    }
    
    for name, token_id in tokens.items():
        balance = await client.get_token_balance(token_id)
        if balance > 0:
            print(f'  {name}: {balance:.2f} shares')
        else:
            print(f'  {name}: 0 (resolved/redeemed)')

asyncio.run(main())
