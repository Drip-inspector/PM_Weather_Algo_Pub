# CLAUDE.md — Weather Algo V2

## What This Project Is

A Polymarket weather prediction market trading bot built by **Metis Alpha** (Alex + partner). It fetches weather forecasts from multiple providers (via Open-Meteo), compares forecast probabilities to Polymarket bracket prices, calculates edge, and executes trades (paper or live) when edge exceeds thresholds. It bets **NO** on temperature brackets that are far from the forecast.

## Running Instances

There are multiple live VPS instances running this bot. For IPs, SSH access, and operational commands, check the Obsidian vault at `projects/metis/Weather Algo — Infrastructure.md`. If you don't have access to the vault, ask the user for the VPS connection details.

## Self-Improvement Protocol

**After every code correction, bug fix, or non-trivial debugging session**, update `docs/LESSONS_LEARNED.md` with:
- What went wrong or what was misunderstood
- The root cause
- The fix applied
- A concise rule to avoid the same mistake in future sessions

Read `docs/LESSONS_LEARNED.md` at the start of every session involving code changes. This is how institutional knowledge accumulates across sessions. Do not duplicate entries — update existing ones if the lesson evolves.

---

## Quick Start

```bash
# Activate venv
.\venv\Scripts\activate          # Windows
source venv/bin/activate         # Linux/Mac

# Run
python -m src.main paper         # Paper trading (continuous)
python -m src.main live          # Live trading (real money)
python -m src.main scan          # One-off market scan
python -m src.main status        # Current positions
python -m src.main status --live # Live positions
python -m src.main accuracy      # Forecast accuracy report
python -m src.main summary       # Daily summary
```

## Architecture Overview

```
CLI (src/main.py)
  ├─ Paper Engine (src/execution/paper_trade.py)
  │   └─ or Live Engine (src/execution/live_trade.py, extends paper)
  │
  ├─ Market Scan Loop (every 15 min)
  │   ├─ Fetch Polymarket markets + CLOB prices
  │   ├─ Parse brackets (bracket_parser.py)
  │   ├─ Fetch weather forecast (weather_api.py → Open-Meteo)
  │   ├─ Calculate edge (edge_calculator.py, Student's t, df=5)
  │   ├─ Apply conservative_no strategy filter
  │   ├─ Size position (half-Kelly via position_sizer.py)
  │   └─ Execute trade (paper DB or live CLOB order)
  │
  ├─ Forecast Shift Monitor (every 10 min)
  ├─ Stop-Loss Checker (forecast-based, 30% threshold)
  ├─ Resolution Tracker (hourly)
  └─ Discord Alerts + Daily Summary
```

## Key Directory Map

| Path | Purpose |
|------|---------|
| `src/core/` | Config loader, SQLite database, data models |
| `src/data/` | Bracket parsing, weather API, Polymarket API, Wunderground scraping |
| `src/strategy/` | Edge calculation, conservative NO strategy, position sizing, stop-loss |
| `src/execution/` | Paper/live trading engines, CLOB client, order/position management |
| `src/monitoring/` | Discord alerts, daily summaries, on-chain portfolio tracking |
| `src/calibration/` | Historical calibration data loading & analysis |
| `src/utils/` | Rounding rules (critical!), timezone, city utilities |
| `config/` | settings.yaml, cities.yaml, provider_routing.yaml, calibration files |
| `data/` | SQLite DBs (paper_trading.db, live_trading.db), lock files |
| `scripts/` | 130+ analysis, debugging, and one-off fix scripts |
| `docs/` | Internal documentation |

## Critical Domain Rules (Do NOT Violate)

1. **All probability math must be in Celsius.** Brackets from Polymarket may be in F — always convert via `Bracket.to_celsius()` before any edge calculation.

2. **Wunderground rounding matters.** Polymarket resolves using Wunderground, which rounds to whole °F. For Celsius markets this creates a double-rounding chain: actual°C → °F → round(°F) → °C → round(°C). The `src/utils/rounding.py` module handles this. Never bypass it.

3. **Bracket range regex:** Use `r'(\d+)\s*[-–]\s*(\d+)'` for RANGE brackets (e.g., "24-25°F"). The naive `r'-?\d+'` misinterprets the hyphen separator as a negative sign.

4. **Pure asyncio scheduling.** The `schedule` library is NOT used — it blocks the event loop. All timing uses `asyncio.create_task()` + `await asyncio.sleep()`.

5. **Per-city provider routing.** Each city maps to its best weather model via `config/provider_routing.yaml`. Do not fall back to ensemble averaging — that was deprecated.

6. **Live trading has strict limits:** $5 max position, $75 max exposure. Do not change these without explicit user approval.

7. **Student's t-distribution (df=5)** is used for probability calculations (fat tails), not Gaussian.

## Tech Stack

- **Python 3.x** with async/await (asyncio, aiohttp, aiosqlite)
- **SQLite** for persistence (separate paper & live DBs)
- **Open-Meteo API** for weather (ICON, GEM, ARPEGE, ECMWF, UKMO models)
- **Polymarket CLOB API** for market data and live order execution
- **Weather Underground** for actual temperature resolution data
- **Discord webhooks** for trade alerts
- **Polygon blockchain** (chain ID 137) for live trading settlement
- **scipy** (Student's t), **pandas**, **numpy** for calculations
- **loguru** for logging, **click** for CLI, **pyyaml** for config

## Config Files

- `config/settings.yaml` — All trading parameters, schedules, whitelists/blacklists, risk limits
- `config/cities.yaml` — City definitions (lat/lon, airport codes, temp units, NWS zones)
- `config/provider_routing.yaml` — City → weather model mapping + MAE per city
- `config/calibration.yaml` / `calibration_seasonal.yaml` — Uncertainty calibration data
- `.env` — Secrets: `DISCORD_WEBHOOK_URL`, `DISCORD_WEBHOOK_LIVE`, `POLYGON_PRIVATE_KEY`, `RPC_URL`

## Coding Conventions

- **Temps:** `temp_c`, `temp_f`, `high_temp_c`, `uncertainty_c`
- **Prices:** `entry_price`, `market_price`, `forecast_prob`
- **Positions:** `quantity` (USD), `shares` (tokens)
- **Async everywhere** for I/O (aiohttp, aiosqlite)
- **Logging:** `logger.info/debug/warning/error` via loguru
- **Imports:** stdlib → third-party → local
- **No `schedule` library** — pure asyncio only

## Key Formulas

**Edge:** `effective_edge = forecast_prob - market_price - execution_cost`

**Min edge threshold:** `spread + max(0, mae - 0.3) * 0.05` (city-specific)

**Position sizing:** Half-Kelly = `0.5 * (edge / (win_prob * (1 - win_prob))) * bankroll`, capped by `max_position`, `max_exposure`, `max_bankroll_pct`

## Active Whitelists & Blacklists

- **2-day lead:** london, seoul, seattle, miami
- **1-day lead:** above + toronto, new_york, ankara, paris, wellington
- **Blacklisted:** dallas, atlanta

## Database

SQLite with tables: `forecasts`, `market_snapshots`, `trades`, `orders`, `forecast_vs_actual`. Access via `src/core/database.py` (async). Paper and live use separate DB files.

## Testing

```bash
python -m pytest tests/ -v                # Unit tests
python src/utils/rounding.py              # Rounding verification
python -m src.verify_onchain              # On-chain position check
```

## Process Management (Windows)

```powershell
Get-Process python* | ForEach-Object { (Get-WmiObject Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine }
Remove-Item data/paper.lock -ErrorAction SilentlyContinue
Remove-Item data/live.lock -ErrorAction SilentlyContinue
```
