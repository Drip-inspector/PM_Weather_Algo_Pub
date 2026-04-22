"""Fix DB to match actual Polymarket positions from screenshot (2026-02-16)."""

import sqlite3
from datetime import datetime

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("=== CURRENT DB STATE ===")
cur.execute('SELECT trade_id, bracket_title, shares, entry_price FROM trades WHERE status = "open"')
for row in cur.fetchall():
    print(f"  {row[1][:50]}... | {row[2]:.2f} shares @ ${row[3]:.4f}")

print("\n=== FIXING DB ===")

# 1. Delete Wellington (0 shares, failed order, blacklisted)
cur.execute('DELETE FROM trades WHERE bracket_title LIKE "%Wellington%" AND shares = 0')
deleted = cur.rowcount
print(f"1. Deleted Wellington (0 shares): {deleted} rows")

# 2. Check if we have two Toronto positions (Feb 17 and Feb 18)
cur.execute('SELECT COUNT(*) FROM trades WHERE bracket_title LIKE "%Toronto%" AND status = "open"')
toronto_count = cur.fetchone()[0]
print(f"2. Toronto positions in DB: {toronto_count}")

# From screenshot, we need:
# - Toronto 5°C Feb 17: 88¢ entry, 5.7 shares
# - Toronto 5°C Feb 18: 81¢ entry, 5.8 shares

# Check what Toronto entries we have
cur.execute('SELECT bracket_title, entry_price, shares FROM trades WHERE bracket_title LIKE "%Toronto%" AND status = "open"')
toronto_rows = cur.fetchall()
print("   Existing Toronto entries:")
for row in toronto_rows:
    print(f"     {row[0][:60]} | ${row[1]:.2f} | {row[2]:.2f} shares")

# If we only have 1 Toronto, add the second one (Feb 18)
if toronto_count == 1:
    import uuid
    trade_id = str(uuid.uuid4())
    cur.execute('''
        INSERT INTO trades (
            trade_id, market_id, bracket_id, bracket_title, direction,
            entry_price, quantity, shares, timestamp, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
    ''', (
        trade_id,
        "toronto_5c_feb18",
        "toronto_5c_feb18_bracket",
        "Will the highest temperature in Toronto be 5°C on February 18?",
        "BUY_NO",
        0.81,  # Entry price from screenshot
        4.69,  # Bet amount
        5.8,   # Shares
        datetime.utcnow().isoformat(),
    ))
    print(f"   Added Toronto Feb 18 position: 5.8 shares @ $0.81")

conn.commit()

print("\n=== UPDATED DB STATE ===")
cur.execute('SELECT bracket_title, shares, entry_price FROM trades WHERE status = "open"')
rows = cur.fetchall()
total = 0
for row in rows:
    cost = row[1] * row[2]
    total += cost
    print(f"  {row[0][:55]}... | {row[1]:.2f} @ ${row[2]:.2f} = ${cost:.2f}")

print(f"\nTotal positions: {len(rows)}")
print(f"Total exposure: ${total:.2f}")

conn.close()
