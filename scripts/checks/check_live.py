import sqlite3
conn = sqlite3.connect('data/live_trading.db')
c = conn.cursor()
c.execute("SELECT COUNT(*) FROM trades WHERE status='open'")
print(f"Open positions: {c.fetchone()[0]}")
c.execute("SELECT COUNT(*) FROM trades WHERE status='closed'")
print(f"Closed positions: {c.fetchone()[0]}")
c.execute("SELECT SUM(realized_pnl) FROM trades WHERE status='closed'")
result = c.fetchone()[0]
print(f"Realized PnL: ${result:.2f}" if result else "Realized PnL: $0.00")
c.execute("SELECT SUM(quantity) FROM trades WHERE status='open'")
result = c.fetchone()[0]
print(f"Open exposure: ${result:.2f}" if result else "Open exposure: $0.00")
conn.close()
