# Weather Bot Live Trading Daemon
# Restarts automatically if it crashes

$ErrorActionPreference = "Continue"
$botPath = "C:\Users\Administrator\Prediction Market Bots\Weather-algo"
$venvPython = "$botPath\venv\Scripts\python.exe"
$logFile = "$botPath\logs\daemon_live.log"

Set-Location $botPath

function Write-Log {
    param($Message)
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$timestamp | $Message" | Tee-Object -FilePath $logFile -Append
}

Write-Log "Starting live trading daemon..."

while ($true) {
    Write-Log "Starting live trading bot..."
    
    $process = Start-Process -FilePath $venvPython `
        -ArgumentList "-m", "src.main", "live" `
        -WorkingDirectory $botPath `
        -PassThru `
        -NoNewWindow `
        -RedirectStandardError "$botPath\logs\live_stderr.log"
    
    Write-Log "Bot started with PID: $($process.Id)"
    
    # Wait for process to exit
    $process.WaitForExit()
    $exitCode = $process.ExitCode
    
    Write-Log "Bot exited with code: $exitCode"
    
    # Wait before restart
    Write-Log "Waiting 30 seconds before restart..."
    Start-Sleep -Seconds 30
}
