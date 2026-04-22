# -*- coding: utf-8 -*-
"""Verify actual outcomes for all our trades."""
import asyncio
import sqlite3
import requests
import math
import sys
sys.path.insert(0, ".")

from src.execution.polymarket_client import PolymarketClient

async def main():
    print("=" * 70)
    print("VERIFYING ACTUAL OUTCOMES")
    print("=" * 70)
    
    # 1. Check Seoul Feb 13 actual temperature
    print("\n1. SEOUL FEB 13 ACTUAL TEMPERATURE:")
    print("-" * 50)
    
    lat, lon = 37.5665, 126.9780
    url = f'https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date=2026-02-13&end_date=2026-02-13&daily=temperature_2m_max&hourly=temperature_2m&timezone=Asia/Seoul'
    resp = requests.get(url)
    data = resp.json()
    
    daily_max = data['daily']['temperature_2m_max'][0]
    print(f"  Open-Meteo daily max: {daily_max}C ({daily_max*9/5+32:.1f}F)")
    
    # Find hourly peak
    max_temp = max(data['hourly']['temperature_2m'])
    print(f"  Hourly peak: {max_temp}C ({max_temp*9/5+32:.1f}F)")
    
    # Check what Wunderground would show (48F = 8.89C as Alex said)
    wu_temp_f = 48
    wu_temp_c = (wu_temp_f - 32) * 5/9
    print(f"  Wunderground (per Alex): {wu_temp_f}F = {wu_temp_c:.2f}C")
    
    # Rounding analysis
    print("\n  ROUNDING ANALYSIS:")
    print(f"    Raw: {wu_temp_c:.2f}C")
    print(f"    Standard round: {round(wu_temp_c)}C")
    print(f"    Ceiling: {math.ceil(wu_temp_c)}C")
    print(f"    Floor: {math.floor(wu_temp_c)}C")
    
    print(f"\n    For '>=9C' bracket:")
    print(f"    If raw ({wu_temp_c:.2f}C): NO wins (we win)")
    print(f"    If rounded to 9C: YES wins (we lose)")
    
    if round(wu_temp_c) >= 9:
        print(f"\n    [!] Standard rounding makes us LOSE!")
    
    # 2. Check on-chain balances for all positions
    print("\n\n2. ON-CHAIN TOKEN BALANCES:")
    print("-" * 50)
    
    client = PolymarketClient()
    usdc = await client.get_usdc_balance()
    print(f"  Current USDC: ${usdc:.2f}")
    
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT trade_id, bracket_title, direction, shares, entry_price, status, clob_token_id
        FROM trades
        ORDER BY bracket_title
    """)
    trades = cur.fetchall()
    
    print(f"\n  Checking {len(trades)} trades:")
    
    total_cost = 0
    total_value = 0
    
    for t in trades:
        trade_id, title, direction, shares, price, status, token_id = t
        title = (title or "").replace('\u00b0', 'deg')[:50]
        shares = shares or 0
        price = price or 0
        cost = shares * price
        total_cost += cost
        
        # Check chain balance
        if token_id:
            balance = await client.get_token_balance(token_id)
        else:
            balance = 0
        
        # Determine value
        if balance > 0.01:
            # Has tokens - either still open or waiting redemption
            value = balance * 1.0  # At $1 if wins
            token_status = "HAS TOKENS"
        else:
            # No tokens
            if status in ('redeemed', 'resolved_won'):
                value = shares * 1.0  # Already got $1/share
                token_status = "REDEEMED"
            else:
                value = 0  # Lost
                token_status = "LOST/EMPTY"
        
        print(f"\n  {title}...")
        print(f"    Direction: {direction}")
        print(f"    DB shares: {shares:.2f} @ ${price:.2f} = ${cost:.2f}")
        print(f"    Chain balance: {balance:.2f}")
        print(f"    DB status: {status}")
        print(f"    Token status: {token_status}")
        
        total_value += value
    
    # 3. Calculate actual P&L
    print("\n\n3. ACTUAL P&L CALCULATION:")
    print("-" * 50)
    print(f"  Starting capital: $50.00 (assumed)")
    print(f"  Current USDC: ${usdc:.2f}")
    print(f"  Token value on chain: ${total_value:.2f}")
    print(f"  Total portfolio: ${usdc + total_value:.2f}")
    print(f"  Total invested: ${total_cost:.2f}")
    print(f"  Implied P&L: ${(usdc + total_value) - 50:.2f}")
    
    conn.close()

if __name__ == "__main__":
    asyncio.run(main())
