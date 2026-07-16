$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$frontendRoot = Join-Path $projectRoot '12_frontend\qiming-chat-vue'
$adminFrontendRoot = Join-Path $projectRoot '12_frontend\qiming-admin'
$devPorts = @(8000, 5173, 5174)

Write-Host '[1/3] Stopping project python/node processes...' -ForegroundColor Cyan
Get-CimInstance Win32_Process |
  Where-Object {
    (
      $_.Name -in @('python.exe', 'python3.exe', 'node.exe')
    ) -and (
      $_.CommandLine -match [regex]::Escape($projectRoot) -or
      $_.CommandLine -match [regex]::Escape($frontendRoot) -or
      $_.CommandLine -match [regex]::Escape($adminFrontendRoot) -or
      $_.CommandLine -match 'uvicorn app.main:app' -or
      $_.CommandLine -match 'vite'
    )
  } |
  ForEach-Object {
    try {
      Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
      Write-Host ("Stopped PID {0} ({1})" -f $_.ProcessId, $_.Name) -ForegroundColor Yellow
    } catch {
      Write-Host ("Skip PID {0}: {1}" -f $_.ProcessId, $_.Exception.Message) -ForegroundColor DarkYellow
    }
  }

Write-Host '[2/3] Closing stale dev PowerShell windows...' -ForegroundColor Cyan
Get-CimInstance Win32_Process |
  Where-Object {
    $_.Name -eq 'powershell.exe' -and
    $_.ProcessId -ne $PID -and
    $_.CommandLine -match [regex]::Escape($projectRoot) -and (
      $_.CommandLine -match 'uvicorn app.main:app' -or
      $_.CommandLine -match 'pnpm' -or
      $_.CommandLine -match 'vite' -or
      $_.CommandLine -match 'qiming-chat-vue' -or
      $_.CommandLine -match 'qiming-admin'
    )
  } |
  ForEach-Object {
    try {
      Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
      Write-Host ("Closed PowerShell PID {0}" -f $_.ProcessId) -ForegroundColor Yellow
    } catch {
      Write-Host ("Skip PowerShell PID {0}: {1}" -f $_.ProcessId, $_.Exception.Message) -ForegroundColor DarkYellow
    }
  }

Write-Host '[3/3] Releasing local dev ports 8000/5173/5174...' -ForegroundColor Cyan
$portProcessIds = @()
foreach ($port in $devPorts) {
  $lines = netstat -ano | Select-String (":$port\s")
  foreach ($line in $lines) {
    $parts = ($line.Line -split '\s+') | Where-Object { $_ }
    if ($parts.Count -lt 5) { continue }
    if ($parts[0] -notin @('TCP', 'UDP')) { continue }
    if ($parts[1] -notmatch ":$port$") { continue }
    $processIdText = $parts[-1]
    $processIdValue = 0
    if ([int]::TryParse($processIdText, [ref]$processIdValue) -and $processIdValue -gt 0 -and $processIdValue -ne $PID) {
      $portProcessIds += $processIdValue
    }
  }
}

$portProcessIds |
  Sort-Object -Unique |
  ForEach-Object {
    try {
      $process = Get-Process -Id $_ -ErrorAction Stop
      if ($process.ProcessName -notin @('node', 'python', 'python3', 'powershell', 'pwsh')) {
        Write-Host ("Skip PID {0} on dev port: process is {1}" -f $_, $process.ProcessName) -ForegroundColor DarkYellow
        return
      }
      Stop-Process -Id $_ -Force -ErrorAction Stop
      Write-Host ("Released dev port by stopping PID {0} ({1})" -f $_, $process.ProcessName) -ForegroundColor Yellow
    } catch {
      Write-Host ("Skip PID {0}: {1}" -f $_, $_.Exception.Message) -ForegroundColor DarkYellow
    }
  }

Write-Host 'Local dev processes stop command finished.' -ForegroundColor Green
