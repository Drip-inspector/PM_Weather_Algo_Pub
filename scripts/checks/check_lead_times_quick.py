import sqlite3

conn = sqlite3.connect('data/calibration/seasonal_calibration.db')
cursor = conn.cursor()

# Check lead_days in forecast_errors
cursor.execute('SELECT DISTINCT lead_days, COUNT(*) as cnt FROM forecast_errors GROUP BY lead_days ORDER BY lead_days')
results = cursor.fetchall()
print('Lead days in forecast_errors:')
for lead, count in results:
    print(f'  {lead}d: {count} records')

# Get sample of 0d if exists
cursor.execute('SELECT * FROM forecast_errors WHERE lead_days = 0 LIMIT 5')
rows = cursor.fetchall()
if rows:
    print('\nSample 0d records:', rows)
else:
    print('\nNo 0d records found')

# Check what lead days exist in historical_forecasts
cursor.execute('SELECT DISTINCT lead_days, COUNT(*) as cnt FROM historical_forecasts GROUP BY lead_days ORDER BY lead_days')
results = cursor.fetchall()
print('\nLead days in historical_forecasts:')
for lead, count in results:
    print(f'  {lead}d: {count} records')

conn.close()
