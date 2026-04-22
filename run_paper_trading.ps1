# Paper Trading Daemon - Runs 24/7 with auto-restart
# Run as: powershell -ExecutionPolicy Bypass -File run_paper_trading.ps1

$ErrorActionPreference = "Continue"
$botPath = "C:\Users\Administrator\Prediction Market Bots\Weather-algo"
$pythonPath = "$botPath\venv\Scripts\python.exe"
$logPath = "$botPath\logs\daemon.log"

# Create logs directory if needed
New-Item -ItemType Directory -Force -Path "$botPath\logs" | Out-Null

function Write-Log {
    param([string]$Message)
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$timestamp | $Message" | Tee-Object -FilePath $logPath -Append
}

Write-Log "=== Paper Trading Daemon Starting ==="
Write-Log "Bot Path: $botPath"
Write-Log "Python: $pythonPath"

$restartCount = 0
$maxRestarts = 100  # Will restart up to 100 times before giving up

while ($restartCount -lt $maxRestarts) {
    Write-Log "Starting paper trading (restart #$restartCount)..."
    
    try {
        Set-Location $botPath
        
        # Run paper trading and capture output
        $process = Start-Process -FilePath $pythonPath `
            -ArgumentList "-m", "src.main", "paper" `
            -WorkingDirectory $botPath `
            -NoNewWindow `
            -PassThru `
            -RedirectStandardOutput "$botPath\logs\paper_stdout.log" `
            -RedirectStandardError "$botPath\logs\paper_stderr.log"
        
        Write-Log "Process started with PID: $($process.Id)"
        
        # Wait for process to exit
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        
        Write-Log "Process exited with code: $exitCode"
        
    } catch {
        Write-Log "ERROR: $($_.Exception.Message)"
    }
    
    $restartCount++
    
    # Wait before restart (exponential backoff capped at 5 minutes)
    $waitSeconds = [Math]::Min(30 * $restartCount, 300)
    Write-Log "Waiting $waitSeconds seconds before restart..."
    Start-Sleep -Seconds $waitSeconds
}

Write-Log "=== Daemon stopped after $maxRestarts restarts ==="
