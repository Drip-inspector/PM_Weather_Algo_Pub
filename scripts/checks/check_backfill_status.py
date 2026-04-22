#!/usr/bin/env python3
"""Check calibration backfill status."""

import sqlite3
import os

db_path = 'data/calibration.db'

if not os.path.exists(db_path):
    print(f"ERROR: {db_path} does not exist")
    exit(1)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# List all tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print("Tables in calibration.db:")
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

# Try to get lead time breakdown if the table exists
for table in tables:
    tname = table[0]
    cursor.execute(f"PRAGMA table_info({tname})")
    cols = [c[1] for c in cursor.fetchall()]
    
    if 'lead_time_days' in cols:
        print(f"\n{tname} by lead_time_days:")
        cursor.execute(f"""
            SELECT lead_time_days, COUNT(*) as cnt
            FROM {tname} 
            GROUP BY lead_time_days
            ORDER BY lead_time_days
        """)
        for row in cursor.fetchall():
            print(f"  Lead {row[0]}d: {row[1]:,} records")
        
        # Check by city for each lead time
        if 'city' in cols:
            print(f"\nBreakdown by city and lead time:")
            cursor.execute(f"""
                SELECT city, lead_time_days, COUNT(*) 
                FROM {tname} 
                GROUP BY city, lead_time_days
                ORDER BY city, lead_time_days
            """)
            current_city = None
            for row in cursor.fetchall():
                if row[0] != current_city:
                    current_city = row[0]
                    print(f"\n  {current_city}:")
                print(f"    {row[1]}d: {row[2]} records")

conn.close()
