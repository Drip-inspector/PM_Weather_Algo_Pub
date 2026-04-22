"""Check Wellington forecast accuracy."""

import sqlite3
import os

# Check what databases exist
db_files = [
    'backtest/backtest_results.db', 
    'data/weather_algo.db', 
    'data/paper_trades.db', 
    'data/live_trades.db',
    'backtest_v2/backtest.db'
]

for db_file in db_files:
    if os.path.exists(db_file):
        conn = sqlite3.connect(db_file)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [t[0] for t in cur.fetchall()]
        print(f'{db_file}: {tables}')
        conn.close()
    else:
        print(f'{db_file}: NOT FOUND')

# Check backtest_v2 for Wellington data
if os.path.exists('backtest_v2/backtest.db'):
    print('\n--- Checking backtest_v2/backtest.db ---')
    conn = sqlite3.connect('backtest_v2/backtest.db')
    cur = conn.cursor()
    
    # Check for Wellington forecasts
    cur.execute("""
        SELECT target_date, forecast_high_c, actual_high_c, 
               ABS(forecast_high_c - actual_high_c) as error,
               source
        FROM forecasts 
        WHERE city = 'wellington' 
        AND actual_high_c IS NOT NULL
        ORDER BY target_date DESC
        LIMIT 15
    """)
    
    rows = cur.fetchall()
    if rows:
        print('\nWellington Recent Forecast Performance:')
        print('Date       | Forecast | Actual | Error  | Source')
        print('-' * 60)
        for row in rows:
            date, forecast, actual, error, source = row
            print(f'{date} | {forecast:>7.1f}°C | {actual:>5.1f}°C | {error:>5.2f}°C | {source}')
        
        # Calculate MAE
        cur.execute("""
            SELECT AVG(ABS(forecast_high_c - actual_high_c)) as mae,
                   COUNT(*) as n
            FROM forecasts 
            WHERE city = 'wellington' 
            AND actual_high_c IS NOT NULL
        """)
        mae, n = cur.fetchone()
        print(f'\nOverall MAE: {mae:.2f}°C (n={n})')
    else:
        print('No Wellington data in forecasts table')
    
    conn.close()
