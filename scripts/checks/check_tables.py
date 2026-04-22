import sqlite3
import os

# List all db files
for f in os.listdir('data'):
    if f.endswith('.db'):
        print(f'=== {f} ===')
        conn = sqlite3.connect(f'data/{f}')
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        for t in tables:
            cursor.execute(f"SELECT COUNT(*) FROM {t[0]}")
            cnt = cursor.fetchone()[0]
            print(f'  {t[0]}: {cnt:,} rows')
        conn.close()
        print()
