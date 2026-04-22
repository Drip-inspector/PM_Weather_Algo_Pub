"""Analyze existing forecast data in all databases."""

import sqlite3
from pathlib import Path
import os

def analyze_db(db_path, name):
    """Analyze a database and show its contents."""
    if not Path(db_path).exists():
        print(f"\n{name}: FILE NOT FOUND")
        return
    
    conn = sqlite3.connect(db_path)
    
    print(f"\n{'='*60}")
    print(f"{name}")
    print(f"Path: {db_path}")
    print(f"Size: {os.path.getsize(db_path) / 1024:.1f} KB")
    print(f"{'='*60}")
    
    # Get tables
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print(f"\nTables: {[t[0] for t in tables]}")
    
    for table in tables:
        table_name = table[0]
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            print(f"\n--- {table_name}: {count:,} records ---")
            
            # Get columns
            cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            col_names = [c[1] for c in cols]
            print(f"Columns: {col_names}")
            
            if count > 0:
                # Sample row
                sample = conn.execute(f"SELECT * FROM {table_name} LIMIT 1").fetchone()
                print(f"Sample: {dict(zip(col_names, sample))}")
                
                # Date range if applicable
                for date_col in ['date', 'target_date', 'timestamp', 'captured_at']:
                    if date_col in col_names:
                        try:
                            dates = conn.execute(f"SELECT MIN({date_col}), MAX({date_col}) FROM {table_name}").fetchone()
                            print(f"Date range ({date_col}): {dates[0]} to {dates[1]}")
                        except:
                            pass
                        break
                
                # Group by city if applicable
                if 'city' in col_names:
                    cities = conn.execute(f"SELECT city, COUNT(*) FROM {table_name} GROUP BY city ORDER BY COUNT(*) DESC").fetchall()
                    print(f"By city: {dict(cities)}")
                
                # Group by source if applicable
                if 'source' in col_names:
                    sources = conn.execute(f"SELECT source, COUNT(*) FROM {table_name} GROUP BY source ORDER BY COUNT(*) DESC LIMIT 10").fetchall()
                    print(f"By source: {dict(sources)}")
                    
        except Exception as e:
            print(f"  Error reading {table_name}: {e}")
    
    conn.close()


# Analyze all relevant databases
databases = [
    ("data/calibration.db", "CALIBRATION DB (seasonal/lead-time data)"),
    ("data/live_trading.db", "LIVE TRADING DB"),
    ("data/trading.db", "PAPER TRADING DB"),
    ("backtest/accuracy.db", "BACKTEST V1 DB"),
    ("backtest_v2/accuracy_study.db", "BACKTEST V2 DB (recent collection)"),
]

print("EXISTING FORECAST DATA INVENTORY")
print("="*60)

for db_path, name in databases:
    try:
        analyze_db(db_path, name)
    except Exception as e:
        print(f"\n{name}: Error - {e}")

print("\n" + "="*60)
print("SUMMARY")
print("="*60)
