# -*- coding: utf-8 -*-
"""Check risk positions and stop loss status."""
import asyncio
import sqlite3
import requests
import sys
sys.path.insert(0, ".")

from src.strategy import forecast_stop_loss

async def main():
    print("=" * 70)
    print("RISK POSITION CHECK")
    print("=" * 70)
    
    # 1. Check ALL Seoul trades
    print("\n1. ALL SEOUL TRADES:")
    conn = sqlite3.connect('data/live_trading.db')
    cur = conn.cursor()
    cur.execute("""
        SELECT trade_id, bracket_title, direction, shares, entry_price, status, realized_pnl
        FROM trades WHERE bracket_title LIKE '%Seoul%'
    """)
    seoul_trades = cur.fetchall()
    
    if seoul_trades:
        for t in seoul_trades:
            trade_id, title, direction, shares, price, status, pnl = t
            title = (title or "").replace('\u00b0', 'deg')
            shares = shares or 0
            price = price or 0
            pnl = pnl or 0
            print(f"  [{status}] {title}")
            print(f"    {direction} | {shares:.2f} shares @ ${price:.2f} | P&L: ${pnl:+.2f}")
    else:
        print("  No Seoul trades found")
    
    # 2. Check current forecasts for risky positions
    print("\n2. FORECAST CHECK FOR RISKY POSITIONS:")
    
    # Toronto Feb 13
    lat, lon = 43.6532, -79.3832
    url = f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max&timezone=America/Toronto&forecast_days=2'
    resp = requests.get(url)
    data = resp.json()
    for date, temp in zip(data['daily']['time'], data['daily']['temperature_2m_max']):
        if '2026-02-13' in date:
            print(f"\n  Toronto Feb 13 Forecast: {temp}C")
            print(f"    We hold NO on 0C -> Need temp to NOT be 0C")
            print(f"    Forecast is {temp}C, which is {abs(temp - 0):.1f}C away from 0C")
            if abs(temp - 0) < 2:
                print(f"    [WARNING] Close to bracket!")
            else:
                print(f"    [SAFE] Well away from bracket")
    
    # NYC Feb 14
    lat, lon = 40.7128, -74.0060
    url = f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max&timezone=America/New_York&forecast_days=3'
    resp = requests.get(url)
    data = resp.json()
    for date, temp in zip(data['daily']['time'], data['daily']['temperature_2m_max']):
        if '2026-02-14' in date:
            temp_f = temp * 9/5 + 32
            print(f"\n  NYC Feb 14 Forecast: {temp}C ({temp_f:.1f}F)")
            print(f"    We hold NO on 42-43F -> Need temp to NOT be 42-43F")
            if 42 <= temp_f <= 43:
                print(f"    [DANGER] Forecast IN bracket!")
            elif abs(temp_f - 42.5) < 3:
                print(f"    [WARNING] Forecast within 3F of bracket!")
            else:
                print(f"    [SAFE] Forecast well away from bracket")
    
    # 3. Check stop loss config
    print("\n3. STOP LOSS STATUS:")
    
    # Get open trades
    cur.execute("""
        SELECT trade_id, bracket_title, direction, shares, entry_price, clob_token_id
        FROM trades WHERE status = 'open' AND shares > 0
    """)
    open_trades = [dict(zip(['trade_id', 'bracket_title', 'direction', 'shares', 'entry_price', 'clob_token_id'], row)) 
                   for row in cur.fetchall()]
    
    print(f"  Open positions to monitor: {len(open_trades)}")
    
    # Load config
    import yaml
    with open("config/settings.yaml") as f:
        config = yaml.safe_load(f)
    
    stop_loss_threshold = config.get("live", {}).get("stop_loss_prob_threshold", 0.25)
    print(f"  Stop loss threshold: {stop_loss_threshold:.0%}")
    print(f"  Forecast stop loss: Running every 10 min")
    print(f"  Wunderground stop loss: Running every 30 min (urgent: 2.5 min)")
    
    # 4. Run manual stop loss check
    print("\n4. MANUAL STOP LOSS CHECK:")
    
    class SimpleConfig:
        def __init__(self, data):
            self._data = data
        def get(self, key, default=None):
            keys = key.split('.')
            val = self._data
            for k in keys:
                if isinstance(val, dict):
                    val = val.get(k)
                else:
                    return default
            return val if val is not None else default
    
    cfg = SimpleConfig(config)
    
    for pos in open_trades:
        title = (pos['bracket_title'] or "").replace('\u00b0', 'deg')[:50]
        print(f"\n  Checking: {title}...")
        
        try:
            should_exit, prob, reason = await forecast_stop_loss.check_position_stop_loss(
                pos, cfg, stop_loss_threshold
            )
            
            if should_exit:
                print(f"    [EXIT TRIGGERED] P={prob:.0%} > {stop_loss_threshold:.0%}")
                print(f"    Reason: {reason}")
            else:
                print(f"    [OK] P={prob:.1%} < {stop_loss_threshold:.0%}")
        except Exception as e:
            print(f"    [ERROR] {e}")
    
    conn.close()

if __name__ == "__main__":
    asyncio.run(main())
