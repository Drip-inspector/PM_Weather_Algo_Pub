"""Analyze calibration databases."""

import sqlite3

databases = [
    "data/calibration/calibration.db",
    "data/calibration/seasonal_calibration.db",
    "data/accuracy.db",
    "data/paper_trading.db",
]

for db_path in databases:
    print(f"\n{'='*60}")
    print(f"DATABASE: {db_path}")
    print(f"{'='*60}")
    
    try:
        conn = sqlite3.connect(db_path)
        
        # Tables
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        print(f"Tables: {[t[0] for t in tables]}")
        
        for table in tables:
            table_name = table[0]
            if table_name.startswith('sqlite'):
                continue
                
            count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            print(f"\n--- {table_name}: {count:,} records ---")
            
            if count == 0:
                continue
            
            # Columns
            cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            col_names = [c[1] for c in cols]
            print(f"Columns: {col_names}")
            
            # Sample
            sample = conn.execute(f"SELECT * FROM {table_name} LIMIT 1").fetchone()
            print(f"Sample: {dict(zip(col_names, sample))}")
            
            # Date range
            for dc in ['date', 'target_date', 'timestamp', 'captured_at', 'observation_date']:
                if dc in col_names:
                    dates = conn.execute(f"SELECT MIN({dc}), MAX({dc}) FROM {table_name}").fetchone()
                    print(f"Date range: {dates[0]} to {dates[1]}")
                    break
            
            # By city
            if 'city' in col_names:
                cities = conn.execute(f"SELECT city, COUNT(*) FROM {table_name} GROUP BY city").fetchall()
                print(f"By city: {dict(cities)}")
            
            # By source
            if 'source' in col_names:
                sources = conn.execute(f"SELECT source, COUNT(*) FROM {table_name} GROUP BY source").fetchall()
                print(f"By source: {dict(sources)}")
            
            # By lead_hours if present
            if 'lead_hours' in col_names:
                leads = conn.execute(f"SELECT lead_hours, COUNT(*) FROM {table_name} GROUP BY lead_hours ORDER BY lead_hours").fetchall()
                print(f"By lead_hours: {dict(leads)}")
        
        conn.close()
        
    except Exception as e:
        print(f"Error: {e}")
