import sqlite3
import os

db_path = 'data/calibration/seasonal_calibration.db'
print(f'DB exists: {os.path.exists(db_path)}')
print(f'DB size: {os.path.getsize(db_path)} bytes')

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# List all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print(f'\nTables found: {[t[0] for t in tables]}')

for table in tables:
    table_name = table[0]
    cursor.execute(f'SELECT COUNT(*) FROM "{table_name}"')
    count = cursor.fetchone()[0]
    print(f'\n=== {table_name}: {count} records ===')
    
    # Show schema
    cursor.execute(f'PRAGMA table_info("{table_name}")')
    cols = cursor.fetchall()
    print(f'Columns: {[c[1] for c in cols]}')
    
    # Show sample
    cursor.execute(f'SELECT * FROM "{table_name}" LIMIT 3')
    for row in cursor.fetchall():
        print(f'  {row}')

conn.close()
