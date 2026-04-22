"""Check calibration backfill status."""
import sqlite3
import os

db_path = 'data/calibration/seasonal_calibration.db'
print(f"DB exists: {os.path.exists(db_path)}")
print(f"DB size: {os.path.getsize(db_path) if os.path.exists(db_path) else 0} bytes")

if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in cur.fetchall()]
    print(f"Tables: {tables}")
    
    for t in tables:
        cur.execute(f"SELECT COUNT(*) FROM {t}")
        print(f"  {t}: {cur.fetchone()[0]} rows")
        
        # Show schema
        cur.execute(f"PRAGMA table_info({t})")
        cols = [r[1] for r in cur.fetchall()]
        print(f"    Columns: {cols}")
    
    # Check if we have lead_time data
    if 'forecasts' in tables:
        cur.execute("SELECT DISTINCT lead_days FROM forecasts ORDER BY lead_days")
        leads = [r[0] for r in cur.fetchall()]
        print(f"\nLead days in forecasts: {leads}")
        
        for lead in leads:
            cur.execute(f"SELECT COUNT(*) FROM forecasts WHERE lead_days = {lead}")
            print(f"  lead_{lead}d: {cur.fetchone()[0]} records")
    
    conn.close()
else:
    print("Database not found!")
