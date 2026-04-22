import sqlite3

# Check both DBs for Feb 15 positions
for db_name in ['data/live_trading.db', 'data/paper_trading.db']:
    print(f"\n=== {db_name} ===")
    try:
        conn = sqlite3.connect(db_name)
        c = conn.cursor()
        
        # Get table schema
        c.execute("PRAGMA table_info(trades)")
        cols = [r[1] for r in c.fetchall()]
        print(f"Columns: {cols}")
        
        # Find Feb 15 positions
        c.execute("SELECT * FROM trades WHERE bracket_title LIKE '%Feb%15%' OR bracket_title LIKE '%February 15%'")
        rows = c.fetchall()
        print(f"Feb 15 positions: {len(rows)}")
        for r in rows:
            # Print relevant fields
            d = dict(zip(cols, r))
            print(f"  - {d.get('bracket_title', 'N/A')[:60]}")
            print(f"    status={d.get('status')}, shares={d.get('shares')}")
        conn.close()
    except Exception as e:
        print(f"Error: {e}")
