import sqlite3
import sys

city = sys.argv[1] if len(sys.argv) > 1 else 'toronto'
date = sys.argv[2] if len(sys.argv) > 2 else '2026-02-13'

conn = sqlite3.connect('data/live_trading.db')
cur = conn.cursor()

cur.execute("""SELECT timestamp, high_temp_c, uncertainty_c, source 
               FROM forecasts 
               WHERE city = ? AND target_date LIKE ?
               ORDER BY timestamp DESC LIMIT 5""", (city, f"{date}%"))
rows = cur.fetchall()

if rows:
    print(f'{city.title()} {date} - Recent Forecasts:')
    for ts, temp, unc, src in rows:
        temp_f = temp * 9/5 + 32
        print(f'  {ts[:16]}: {temp:.1f}C ({temp_f:.1f}F) +/- {unc:.1f}C [{src}]')
else:
    print(f'No cached forecasts for {city} {date}')
