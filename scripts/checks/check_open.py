import sqlite3
conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()
cur.execute("""
    SELECT bracket_title, shares, status, clob_token_id 
    FROM trades 
    WHERE shares > 0.01 
    AND status NOT IN ('redeemed', 'closed', 'resolved_lost')
""")
print("Open positions in DB with shares > 0:")
for row in cur.fetchall():
    print(f"  {row[1]:.2f} shares - [{row[2]}] - {row[0][:55]}...")
    print(f"    Token: {row[3][:40] if row[3] else 'None'}...")
