"""Fix Buenos Aires 29C shares - the trade filled at 5.14 but DB shows 0."""

import sqlite3

conn = sqlite3.connect('data/live_trading.db')

# Find the Buenos Aires 29C position
row = conn.execute("""
    SELECT trade_id, bracket_title, entry_price, shares
    FROM trades 
    WHERE bracket_title LIKE '%Buenos Aires be 29%'
    AND bracket_title LIKE '%February 15%'
""").fetchone()

if row:
    trade_id, title, price, old_shares = row
    print(f"Found: {title}")
    print(f"  Current shares: {old_shares}")
    print(f"  Entry price: ${price}")
    
    # From the logs: TRADE FILLED: BUY_NO 5.14 shares @ $0.9700
    new_shares = 5.14
    new_price = 0.97
    
    conn.execute("""
        UPDATE trades 
        SET shares = ?, entry_price = ?
        WHERE trade_id = ?
    """, (new_shares, new_price, trade_id))
    conn.commit()
    
    print(f"\n[OK] Fixed: shares={new_shares}, price=${new_price}")
else:
    print("Position not found")

# Verify total exposure
print("\n" + "="*60)
rows = conn.execute("""
    SELECT bracket_title, entry_price, shares
    FROM trades 
    WHERE status = 'open'
""").fetchall()

total = 0
for title, price, shares in rows:
    cost = (price or 0) * (shares or 0)
    total += cost

print(f"Total exposure: ${total:.2f}")

conn.close()
