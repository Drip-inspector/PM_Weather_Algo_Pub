import sqlite3

for db_name in ['data/live_trading.db', 'data/paper_trading.db']:
    print(f'=== {db_name} ===')
    conn = sqlite3.connect(db_name)
    c = conn.cursor()
    c.execute("SELECT bracket_title, status, timestamp FROM trades WHERE bracket_title LIKE '%Seoul%' ORDER BY timestamp")
    rows = c.fetchall()
    for row in rows:
        print(f'  {row[0][:65]}')
        print(f'    Status: {row[1]}, Time: {row[2]}')
    if not rows:
        print('  (no Seoul trades)')
    conn.close()
    print()
