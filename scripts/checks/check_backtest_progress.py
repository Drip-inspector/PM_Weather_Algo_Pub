#!/usr/bin/env python3
"""Check backtest progress."""

import sqlite3

conn = sqlite3.connect('backtest/backtest_results.db')
cursor = conn.cursor()

# Total by source
cursor.execute('SELECT source, COUNT(*) FROM forecasts GROUP BY source ORDER BY source')
rows = cursor.fetchall()
total = sum(r[1] for r in rows)
print(f'Total forecasts: {total}')
for row in rows:
    print(f'  {row[0]:20}: {row[1]:5}')

# Lead hours for GFS
print('\nGFS forecasts by lead hours:')
cursor.execute('SELECT lead_hours, COUNT(*) FROM forecasts WHERE source="gfs_seamless" GROUP BY lead_hours')
rows = cursor.fetchall()
for row in rows:
    print(f'  {row[0]:3}h: {row[1]:5}')

# Sample dates
print('\nSample date range (GFS):')
cursor.execute('SELECT MIN(target_date), MAX(target_date) FROM forecasts WHERE source="gfs_seamless"')
row = cursor.fetchone()
print(f'  {row[0]} to {row[1]}')

# Cities covered
cursor.execute('SELECT DISTINCT city FROM forecasts WHERE source="gfs_seamless"')
cities = [r[0] for r in cursor.fetchall()]
print(f'  Cities: {len(cities)} - {cities}')

conn.close()
