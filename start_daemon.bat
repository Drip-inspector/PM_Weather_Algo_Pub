@echo off
REM Start Paper Trading Daemon
REM Can be used with Task Scheduler for auto-start on boot

cd /d "C:\Users\Administrator\Prediction Market Bots\Weather-algo"
powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File "run_paper_trading.ps1"
