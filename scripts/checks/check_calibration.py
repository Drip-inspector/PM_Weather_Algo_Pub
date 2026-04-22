import sqlite3
conn = sqlite3.connect('data/calibration/calibration.db')
cursor = conn.cursor()

# Check tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
print('Tables:', [r[0] for r in cursor.fetchall()])

# Check forecasts count
cursor.execute('SELECT COUNT(*) FROM forecasts')
print('Forecasts:', cursor.fetchone()[0])

# Check actuals count  
cursor.execute('SELECT COUNT(*) FROM actuals')
print('Actuals:', cursor.fetchone()[0])

# Sample data
cursor.execute('SELECT DISTINCT city FROM forecasts LIMIT 10')
print('Cities with forecasts:', [r[0] for r in cursor.fetchall()])

cursor.execute('SELECT MIN(target_date), MAX(target_date) FROM forecasts')
print('Forecast date range:', cursor.fetchone())

cursor.execute('SELECT MIN(date), MAX(date) FROM actuals')
print('Actuals date range:', cursor.fetchone())
