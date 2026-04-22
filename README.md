# Weather Trading Bot

A paper trading bot for weather prediction markets on Polymarket. Uses a multi-model weather ensemble to identify mispricings and simulates trades.

## Features

- **Multi-model ensemble forecasting**: Combines ECMWF, GFS, and NWS forecasts
- **Conservative NO strategy**: Finds brackets where market overestimates probability
- **Paper trading**: Simulates trades without real money
- **Async scheduling**: Uses asyncio for efficient scheduling (no `schedule` library)
- **SQLite database**: Stores forecasts, market snapshots, and trades
- **Discord notifications**: Real-time trade alerts
- **Forecast accuracy tracking**: Validates predictions against actual temperatures

## Critical Bug Fixes Implemented

This implementation includes three critical bug fixes:

1. **Unit conversion** - All probability calculations are done in Celsius. Fahrenheit brackets are converted using `bracket.to_celsius()` before edge calculation.

2. **Bracket range regex** - Fixed regex to handle range brackets correctly. Previously `re.findall(r'-?\d+', "24-25°F")` returned `['24', '-25']` because the hyphen was parsed as a negative sign. Now uses `r'(\d+)\s*[-–]\s*(\d+)'` for RANGE types.

3. **Asyncio scheduling** - Replaced `schedule` library with native `asyncio`. Uses `asyncio.create_task()` for background loops and `await asyncio.sleep()` for timed intervals.

## Installation

```bash
# Create virtual environment
python -m venv venv
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create directories
mkdir data logs

# Set up environment variables (optional)
export DISCORD_WEBHOOK_URL="your_webhook_url"
```

## Configuration

Edit `config/settings.yaml` and `config/cities.yaml` to customize:

- Trading parameters (min edge, execution cost, position sizing)
- Weather API settings (ensemble weights, uncertainty floors)
- Scan schedule (default: 07:15, 13:15, 19:15, 01:15 UTC)
- Discord webhook for notifications

## Usage

### Run Paper Trading

Start the paper trading engine:

```bash
python -m src.main paper
```

This will:
- Run scheduled market scans at configured times
- Monitor forecast shifts every 10 minutes
- Check for market resolutions every hour
- Execute simulated trades based on signals
- Send Discord notifications

### Run Live Trading

Start the live trading engine with real money:

```bash
python -m src.main live
```

**Requirements for live trading:**
- Set environment variables:
  - `POLYGON_PRIVATE_KEY` - Your Polygon wallet private key
  - `POLYMARKET_API_KEY` - CLOB API key
  - `POLYMARKET_API_SECRET` - CLOB API secret
  - `POLYMARKET_API_PASSPHRASE` - CLOB API passphrase
- Ensure USDC is deposited in your Polymarket account

**Live trading safeguards:**
- Separate database (`data/live_trading.db`)
- Lower default limits ($20 max exposure, $5 per position)
- First trade requires interactive confirmation
- Separate Discord webhook for live trade alerts
- All the same monitoring as paper trading

**WARNING:** Live trading uses real money. Start with small amounts and monitor closely.

### One-Off Market Scan

Scan markets and display opportunities without trading:

```bash
# Scan all markets
python -m src.main scan

# Scan specific city
python -m src.main scan --city london
```

### Check Status

View current positions and P&L:

```bash
python -m src.main status
```

### Forecast Accuracy

View forecast accuracy statistics:

```bash
python -m src.main accuracy --days 30
```

### Daily Summary

Generate daily summary report:

```bash
# Today's summary
python -m src.main summary

# Specific date
python -m src.main summary --date 2026-02-08
```

### Clear Positions

Reset all position tracking (useful when restarting bot from scratch):

```bash
# Show warning (no action)
python -m src.main clear

# Actually clear all positions
python -m src.main clear --confirm
```

**WARNING:** This deletes ALL position records (open AND closed). Only use this when you want to restart position tracking from scratch. The bot persists positions through restarts automatically, so you normally don't need this.

---

## Command Cheat Sheet

Quick reference for common operations (run from repo root):

### Bot Control

```powershell
# Start paper trading
python -m src.main paper

# Start live trading
python -m src.main live

# Stop all bot instances (PowerShell)
Get-Process python* | Where-Object { (Get-WmiObject Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine -like "*src.main*" } | Stop-Process -Force

# Stop all bot instances (simple - stops ALL Python)
taskkill /F /IM python.exe

# Find running bot processes
Get-Process python* -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "PID: $($_.Id)"; (Get-WmiObject Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine }

# Check if bot is running
tasklist | findstr python
```

### Market Operations

```powershell
# Scan all markets (no trading)
python -m src.main scan

# Scan specific city
python -m src.main scan --city london

# Check current positions and P&L
python -m src.main status

# View today's summary
python -m src.main summary

# View specific date summary
python -m src.main summary --date 2026-02-23
```

### Database & Maintenance

```powershell
# View forecast accuracy (last 30 days)
python -m src.main accuracy --days 30

# Clear all positions (DANGEROUS)
python -m src.main clear --confirm

# Check database tables (SQLite)
sqlite3 data/paper_trading.db ".tables"

# View open positions in DB
sqlite3 data/paper_trading.db "SELECT * FROM trades WHERE status='open'"
```

### Lock File Management

```powershell
# Remove stale lock (if bot crashed)
Remove-Item data/paper.lock -ErrorAction SilentlyContinue
Remove-Item data/live.lock -ErrorAction SilentlyContinue

# Check for lock files
Get-ChildItem data/*.lock
```

### Logs

```powershell
# View live log (tail)
Get-Content logs/weather_bot.log -Tail 50 -Wait

# Search logs for errors
Select-String -Path logs/*.log -Pattern "ERROR"

# Search logs for specific city
Select-String -Path logs/*.log -Pattern "seoul"
```

### Git Operations

```powershell
# Pull latest changes
git pull origin main

# Check current status
git status

# View recent commits
git log --oneline -10
```

### Environment

```powershell
# Activate virtual environment
.\venv\Scripts\Activate

# Install/update dependencies
pip install -r requirements.txt

# Check Python version
python --version
```

---

## Project Structure

```
weather-trading-bot/
├── src/
│   ├── core/           # Core infrastructure
│   │   ├── config.py   # Configuration loader
│   │   ├── database.py # SQLite database layer
│   │   └── models.py   # Data models
│   ├── data/           # Data fetching
│   │   ├── bracket_parser.py  # Parse Polymarket brackets (Bug Fix #1, #2)
│   │   ├── weather_api.py     # Multi-model weather ensemble
│   │   ├── polymarket_api.py  # Polymarket API client
│   │   └── wunderground.py    # Actual temperature scraper
│   ├── strategy/       # Trading strategy
│   │   ├── edge_calculator.py      # Calculate edge (Bug Fix #1)
│   │   ├── conservative_no.py      # Conservative NO strategy
│   │   ├── position_sizer.py       # Half-Kelly position sizing
│   │   └── shift_detector.py       # Forecast shift monitor (Bug Fix #3)
│   ├── execution/      # Trade execution
│   │   └── paper_trade.py          # Paper trading engine (Bug Fix #3)
│   ├── monitoring/     # Monitoring & alerts
│   │   ├── alerts.py               # Discord notifications
│   │   └── daily_summary.py        # Daily reports
│   └── main.py         # CLI entry point
├── config/
│   ├── settings.yaml   # Bot configuration
│   └── cities.yaml     # City definitions
├── tests/
│   └── test_bracket_parser.py  # Unit tests
└── requirements.txt
```

## How It Works

### 1. Data Collection

- **Weather forecasts**: Fetches ECMWF, GFS, and NWS forecasts
- **Market prices**: Fetches active weather markets from Polymarket
- **Ensemble**: Combines forecasts using weighted average (ECMWF 50%, GFS 30%, NWS 20%)

### 2. Edge Calculation

- Converts Fahrenheit brackets to Celsius (Bug Fix #1)
- Calculates probability using Student's t-distribution (df=5)
- Compares forecast probability to normalized market price
- Deducts 3% execution cost
- Filters by minimum 7% effective edge

### 3. Strategy

**Conservative NO**: Finds brackets where:
- Direction is BUY_NO
- Bracket is 2-4 degrees from forecast center
- Market YES price is 0.10-0.30
- Our calculated probability is significantly lower

### 4. Position Sizing

- Half-Kelly sizing based on edge and win probability
- Hard caps: $100 per position, $500 total exposure, 10% of bankroll

### 5. Execution

- Simulates paper trades with 1 cent slippage
- Stores in SQLite database
- Sends Discord notifications
- Checks for resolutions hourly

## Testing

Run bracket parser tests:

```bash
python tests/test_bracket_parser.py
```

This verifies:
- All 4 bracket types parse correctly
- Range brackets don't confuse hyphen with negative sign (Bug Fix #2)
- Unit conversion works for F→C (Bug Fix #1)
- Unbounded brackets handle negative temperatures

## Known Limitations

- **US markets focus**: NWS API only works for US cities
- **Wunderground scraping**: Fragile, may break if HTML changes
- **No backtesting**: Collecting forward data for future backtests
- **No ML models**: Statistical ensemble only (LSTM deferred)
- **Thin order books**: Weather markets have low liquidity, use limit orders

## Technical Decisions

1. **All probability math in Celsius**: Ensures consistency and avoids unit conversion bugs
2. **Student's t-distribution (df=5)**: Captures fat tails better than normal distribution
3. **Normalized market prices**: Always normalize before comparing to forecast probabilities
4. **Dynamic uncertainty**: Based on model spread, with floor of 1.5°C (multi-source) or 2.5°C (single-source)
5. **Asyncio throughout**: All I/O is async for efficiency
6. **SQLite for storage**: Simple, reliable, no external dependencies

## Verification Steps

After implementation:

1. ✓ Run bracket parser tests
2. ✓ Test unit conversion with NYC example (70-71°F → 21.1-21.7°C)
3. Run paper trading engine for 24 hours
4. Verify scheduled scans execute at correct times
5. Check database for trade records
6. Verify Discord notifications work
7. Check forecast accuracy statistics

## Dependencies

- `aiohttp`: Async HTTP requests
- `pandas`, `numpy`, `scipy`: Data processing and statistics
- `pyyaml`: Configuration files
- `loguru`: Logging
- `click`: CLI interface
- `aiosqlite`: Async SQLite
- `beautifulsoup4`: HTML parsing for Wunderground

**No `schedule` library** (Bug Fix #3)

## License

MIT

## Disclaimer

This bot is for educational and research purposes only. Live trading involves real money and real risk. Start with paper trading to understand the system before going live. Use at your own risk.
