import sqlite3

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

# Show schema
cur.execute('PRAGMA table_info(trades)')
print('=== COLUMNS ===')
for c in cur.fetchall():
    print(f"  {c[1]}: {c[2]}")

# Get all open trades
cur.execute('SELECT * FROM trades WHERE status = "open"')
rows = cur.fetchall()
cols = [desc[0] for desc in cur.description]

print(f'\n=== {len(rows)} OPEN POSITIONS ===')
for row in rows:
    d = dict(zip(cols, row))
    bracket = str(d.get('bracket_title', 'N/A'))
    if len(bracket) > 70:
        bracket = bracket[:70] + '...'
    
    # Extract city from bracket title
    city = 'Unknown'
    for c in ['New York', 'Seattle', 'London', 'Toronto', 'Atlanta', 'Wellington', 'Miami', 'Chicago', 'Dallas']:
        if c.lower() in bracket.lower():
            city = c
            break
    
    print(f"""Position {d.get('id')}:
  Market: {bracket}
  City: {city}
  Direction: {d.get('direction')}
  Entry: ${d.get('entry_price', 0):.4f} | Shares: {d.get('shares', 0):.2f}
  Cost: ${d.get('cost_basis', d.get('entry_price', 0) * d.get('shares', 0)):.2f}
  Token ID: {str(d.get('yes_token_id', d.get('token_id', 'N/A')))[:30]}...
  NO Token: {str(d.get('no_token_id', 'N/A'))[:30]}...
""")

# Calculate total exposure
cur.execute('SELECT SUM(shares * entry_price) FROM trades WHERE status = "open"')
total = cur.fetchone()[0] or 0
print(f"=== TOTAL EXPOSURE: ${total:.2f} ===")

conn.close()
