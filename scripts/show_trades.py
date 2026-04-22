# -*- coding: utf-8 -*-
"""Show all live trades."""
import sqlite3
import sys
import io

# Force UTF-8 output
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("=" * 100)
print("ALL LIVE TRADES")
print("=" * 100)

cur.execute("""
SELECT trade_id, bracket_title, direction, entry_price, shares, status, 
       entry_cost_usd, clob_token_id, no_token_id
FROM trades ORDER BY timestamp
""")

for row in cur.fetchall():
    trade_id, bracket, direction, price, shares, status, cost, token, no_token = row
    # Sanitize bracket for console output
    bracket = bracket.replace('\u00b0', 'deg') if bracket else 'N/A'
    shares = shares or 0
    price = price or 0
    cost = cost or 0
    
    print(f"[{status:8s}] {direction} {bracket}")
    print(f"           {shares:.2f} shares @ ${price:.4f} = ${cost:.2f}")
    print(f"           Token: {token[:30] if token else 'N/A'}...")
    print()

conn.close()
