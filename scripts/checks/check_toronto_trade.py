# -*- coding: utf-8 -*-
"""Check Toronto -2C Feb 12 trade details."""
import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("Toronto -2C Feb 12 Trade Details:")
print("=" * 60)

cur.execute("""
    SELECT * FROM trades 
    WHERE bracket_title LIKE '%Toronto%-2%February 12%'
""")

row = cur.fetchone()
if row:
    # Get column names
    cur.execute("PRAGMA table_info(trades)")
    cols = [c[1] for c in cur.fetchall()]
    
    trade_id = None
    for col, val in zip(cols, row):
        print(f"  {col}: {val}")
        if col == 'trade_id':
            trade_id = val

    # Check if there are any orders for this trade
    print("\n\nOrders for this trade:")
    print("-" * 60)

    if trade_id:
        cur.execute("SELECT * FROM orders WHERE trade_id = ?", (trade_id,))
        orders = cur.fetchall()
        
        if orders:
            cur.execute("PRAGMA table_info(orders)")
            order_cols = [c[1] for c in cur.fetchall()]
            for order in orders:
                print("\nOrder:")
                for col, val in zip(order_cols, order):
                    print(f"  {col}: {val}")
        else:
            print("  No orders found for this trade")
else:
    print("  Trade not found!")

# Also check all trades to see if there's another Toronto Feb 12
print("\n\nAll Toronto trades:")
print("-" * 60)
cur.execute("""
    SELECT trade_id, bracket_title, shares, entry_price, status
    FROM trades WHERE bracket_title LIKE '%Toronto%'
""")
for row in cur.fetchall():
    trade_id, title, shares, price, status = row
    title = (title or "").replace('\u00b0', 'deg')
    print(f"  [{status}] {title}")
    print(f"       shares: {shares}, price: ${price}")

conn.close()
