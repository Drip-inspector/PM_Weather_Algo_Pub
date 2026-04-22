import sqlite3

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
c = conn.cursor()

# Get tables
c.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in c.fetchall()]
print('Tables:', tables)

for t in tables:
    c.execute(f"PRAGMA table_info({t})")
    cols = [col[1] for col in c.fetchall()]
    print(f'\n{t}: {cols}')
    c.execute(f"SELECT COUNT(*) FROM {t}")
    print(f'  Rows: {c.fetchone()[0]}')
    c.execute(f"SELECT * FROM {t} LIMIT 2")
    for row in c.fetchall():
        print(f'  Sample: {row}')

conn.close()
