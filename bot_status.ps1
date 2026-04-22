# Quick status check for Weather Trading Bot
$botPath = "C:\Users\Administrator\Prediction Market Bots\Weather-algo"

Write-Host "=== Weather Trading Bot Status ===" -ForegroundColor Cyan

# Check scheduled task
$task = Get-ScheduledTask -TaskName "WeatherBotPaperTrading" -ErrorAction SilentlyContinue
if ($task) {
    Write-Host "Task State: $($task.State)" -ForegroundColor $(if($task.State -eq "Running"){"Green"}else{"Yellow"})
}

# Check Python processes
$procs = Get-Process -Name python -ErrorAction SilentlyContinue
if ($procs) {
    Write-Host "Python Processes: $($procs.Count)" -ForegroundColor Green
    $procs | ForEach-Object { Write-Host "  PID $($_.Id) started $($_.StartTime)" }
} else {
    Write-Host "Python Processes: NONE" -ForegroundColor Red
}

# Show recent logs
Write-Host "`n=== Recent Activity ===" -ForegroundColor Cyan
Get-Content "$botPath\logs\paper_stderr.log" -Tail 10 -ErrorAction SilentlyContinue

# Show open positions from DB
Write-Host "`n=== Open Positions ===" -ForegroundColor Cyan
Set-Location $botPath
& "$botPath\venv\Scripts\python.exe" show_positions.py
