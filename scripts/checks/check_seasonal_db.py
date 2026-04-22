#!/usr/bin/env python3
"""Check seasonal calibration database status."""

import sqlite3
import os

db_path = 'data/calibration/seasonal_calibration.db'

if not os.path.exists(db_path):
    print(f"ERROR: {db_path} does not exist")
    exit(1)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# List all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print(f"Tables in {db_path}:")
for t in tables:
    print(f"  - {t[0]}")
    cursor.execute(f"PRAGMA table_info({t[0]})")
    cols = cursor.fetchall()
    for c in cols:
        print(f"      {c[1]} ({c[2]})")
    
    # Count rows
    cursor.execute(f"SELECT COUNT(*) FROM {t[0]}")
    count = cursor.fetchone()[0]
    print(f"      Total rows: {count}")

print("\n" + "="*60)

# Get lead time breakdown
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()

for table in tables:
    tname = table[0]
    cursor.execute(f"PRAGMA table_info({tname})")
    cols = [c[1] for c in cursor.fetchall()]
    
    if 'lead_time_days' in cols or 'lead_days' in cols:
        lead_col = 'lead_time_days' if 'lead_time_days' in cols else 'lead_days'
        print(f"\n{tname} by {lead_col}:")
        cursor.execute(f"""
            SELECT {lead_col}, COUNT(*) as cnt
            FROM {tname} 
            GROUP BY {lead_col}
            ORDER BY {lead_col}
        """)
        for row in cursor.fetchall():
            print(f"  Lead {row[0]}d: {row[1]:,} records")

conn.close()
