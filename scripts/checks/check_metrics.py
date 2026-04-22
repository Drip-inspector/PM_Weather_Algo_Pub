import sqlite3

conn = sqlite3.connect('backtest/backtest_results.db')
cursor = conn.cursor()

# Check schema
cursor.execute('PRAGMA table_info(metrics)')
columns = [r[1] for r in cursor.fetchall()]
print(f'metrics columns: {columns}')

# Get all metrics
cursor.execute('SELECT * FROM metrics ORDER BY source, city')
rows = cursor.fetchall()

print(f'\nTotal metrics: {len(rows)}')
print('\nSource | City | MAE (°C)')
print('-' * 50)

for row in rows:
    d = dict(zip(columns, row))
    # Find the MAE column
    mae = d.get('mae_c') or d.get('mae') or d.get('mean_abs_error')
    print(f"{d.get('source', 'N/A'):20} | {d.get('city', 'N/A'):15} | {mae:.2f}" if mae else d)

conn.close()
