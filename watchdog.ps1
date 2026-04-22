# Weather Bot Watchdog - Checks if live+paper bots are running, restarts if not
# Called by OpenClaw cron every 5 minutes

$botPath = "C:\Users\Administrator\Prediction Market Bots\Weather-algo"
$logPath = "$botPath\logs\watchdog.log"
$python  = "$botPath\venv\Scripts\python.exe"

function Write-Log {
    param([string]$Message)
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$timestamp | $Message" | Out-File -FilePath $logPath -Append
}

# Get all python processes and their command lines
$allProcs = Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction SilentlyContinue

$liveRunning  = $false
$paperRunning = $false

foreach ($proc in $allProcs) {
    $cmd = $proc.CommandLine
    if ($cmd -match "src\.main\s+live")  { $liveRunning  = $true }
    if ($cmd -match "src\.main\s+paper") { $paperRunning = $true }
}

$status = @()

if (-not $liveRunning) {
    Write-Log "LIVE bot not found - restarting"
    Start-Process -FilePath $python `
        -ArgumentList "-m", "src.main", "live" `
        -WorkingDirectory $botPath `
        -WindowStyle Hidden `
        -RedirectStandardOutput "$botPath\logs\live_bot.log" `
        -RedirectStandardError  "$botPath\logs\live_bot_err.log"
    Write-Log "LIVE bot started"
    $status += "RESTARTED live bot"
} else {
    Write-Log "LIVE bot running OK"
}

if (-not $paperRunning) {
    Write-Log "PAPER bot not found - restarting"
    Start-Process -FilePath $python `
        -ArgumentList "-m", "src.main", "paper" `
        -WorkingDirectory $botPath `
        -WindowStyle Hidden `
        -RedirectStandardOutput "$botPath\logs\paper_bot.log" `
        -RedirectStandardError  "$botPath\logs\paper_bot_err.log"
    Write-Log "PAPER bot started"
    $status += "RESTARTED paper bot"
} else {
    Write-Log "PAPER bot running OK"
}

if ($status.Count -gt 0) {
    Write-Output ($status -join ", ")
} else {
    Write-Output "OK: live + paper bots running"
}
