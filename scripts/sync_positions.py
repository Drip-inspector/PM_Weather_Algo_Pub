"""Compare DB positions to what's shown on Polymarket."""

import sqlite3

# What Polymarket shows (from screenshot):
pm_positions = [
    ("London 10C", 5.00, 6.74),
    ("London 11C", 5.00, 6.41),
    ("Toronto 2C", 5.00, 5.58),
    ("Buenos Aires b...", 5.00, 5.49),
    ("NYC", 5.00, 5.45),
    ("London 11C (2)", 5.00, 5.22),
    ("Buenos Aires b... (2)", 4.92, 5.14),
    ("Toronto 5C", 5.00, 5.09),
    ("Toronto 5C or higher", 4.69, 4.55),
    ("Wellington", 4.99, 4.11),
    ("Seattle", 5.00, 3.96),
]

print("POLYMARKET UI SHOWS:")
print("="*50)
pm_total = sum(bet for _, bet, _ in pm_positions)
print(f"{len(pm_positions)} positions, ${pm_total:.2f} exposure")
print()

# What our DB shows:
conn = sqlite3.connect('data/live_trading.db')
db_positions = conn.execute('''
    SELECT bracket_title, entry_cost_usd 
    FROM trades 
    WHERE status = 'open'
''').fetchall()

print("DATABASE SHOWS:")
print("="*50)
db_total = sum(c for _, c in db_positions if c)
print(f"{len(db_positions)} positions, ${db_total:.2f} exposure")
print()

for title, cost in db_positions:
    print(f"  {title[:45]}: ${cost:.2f}")

print()
print("DISCREPANCY:")
print("="*50)
print(f"PM: {len(pm_positions)} positions, ${pm_total:.2f}")
print(f"DB: {len(db_positions)} positions, ${db_total:.2f}")
print(f"Missing: {len(pm_positions) - len(db_positions)} positions, ${pm_total - db_total:.2f}")

conn.close()
