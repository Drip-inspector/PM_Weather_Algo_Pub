import sqlite3

# Check live_trading.db
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

print("="*60)
print("LIVE TRADES - Seoul")
print("="*60)

cur.execute("""
    SELECT id, market_slug, market_question, side, entry_price, shares, status, pnl, created_at
    FROM trades 
    WHERE market_question LIKE '%Seoul%'
    ORDER BY created_at DESC
""")
cols = [d[0] for d in cur.description]
rows = cur.fetchall()
print(f"Found {len(rows)} Seoul trades")
for row in rows:
    print()
    for i, col in enumerate(cols):
        print(f"  {col}: {row[i]}")

print()
print("="*60)
print("RECENT FORECASTS - Seoul")
print("="*60)

cur.execute("""
    SELECT city, target_date, temp_high_f, created_at
    FROM forecasts 
    WHERE city LIKE '%Seoul%' OR city LIKE '%seoul%'
    ORDER BY created_at DESC
    LIMIT 5
""")
for row in cur.fetchall():
    print(f"  {row}")

conn.close()
