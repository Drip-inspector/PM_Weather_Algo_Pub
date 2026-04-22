"""Investigate Seoul position failure."""
import sqlite3
from datetime import datetime, timedelta

conn = sqlite3.connect('data/live_trading.db')
c = conn.cursor()

print("=" * 70)
print("SEOUL INVESTIGATION - What went wrong?")
print("=" * 70)

# 1. All Seoul trades
print("\n=== ALL SEOUL TRADES ===")
c.execute("""
    SELECT trade_id, bracket_title, direction, entry_price, quantity, timestamp, status 
    FROM trades 
    WHERE bracket_title LIKE '%Seoul%' 
    ORDER BY timestamp
""")
for row in c.fetchall():
    print(f"  {row[1]}")
    print(f"    Direction: {row[2]}, Entry: ${row[3]}, Qty: ${row[4]}, Status: {row[6]}")
    print(f"    Timestamp: {row[5]}")
    print()

# 2. Seoul forecasts for Feb 12 and Feb 13
print("\n=== SEOUL FORECASTS ===")
c.execute("""
    SELECT timestamp, target_date, source, high_temp_c, uncertainty_c 
    FROM forecasts 
    WHERE city='seoul' 
    ORDER BY timestamp DESC 
    LIMIT 30
""")
for row in c.fetchall():
    ts, target, source, temp, unc = row
    print(f"  {ts[:16]} -> Target: {target[:10] if target else 'N/A'}")
    print(f"    Forecast: {temp:.1f}C +/- {unc:.1f}C")
    print()

# 3. Check market snapshots for Seoul Feb 12
print("\n=== SEOUL MARKET SNAPSHOTS ===")
c.execute("""
    SELECT timestamp, target_date, brackets, prices 
    FROM market_snapshots 
    WHERE city='seoul' 
    ORDER BY timestamp DESC 
    LIMIT 10
""")
for row in c.fetchall():
    ts, target, brackets, prices = row
    print(f"  {ts[:16]} -> Target: {target[:10] if target else 'N/A'}")
    # Just show we have data
    print(f"    Has bracket data: {len(brackets) > 10}")

conn.close()

print("\n" + "=" * 70)
print("ANALYSIS:")
print("=" * 70)
print("""
Questions to answer:
1. Was the position for Feb 12 or Feb 13?
2. What was our forecast for Seoul on the resolution date?
3. What was the actual temperature (Wunderground)?
4. Why didn't stop-loss trigger if forecast showed risk?

Check Wunderground: https://www.wunderground.com/history/daily/kr/seoul/RKSS/date/2026-2-12
""")
