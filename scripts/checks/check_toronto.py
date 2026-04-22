import sqlite3

conn = sqlite3.connect('data/paper_trading.db')
c = conn.cursor()

# List tables
c.execute("SELECT name FROM sqlite_master WHERE type='table'")
print("Tables:", [r[0] for r in c.fetchall()])

# Find Toronto positions
c.execute("SELECT * FROM trades WHERE bracket_title LIKE '%Toronto%'")
rows = c.fetchall()
print(f"\nToronto positions ({len(rows)}):")
for r in rows:
    print(r)

conn.close()
