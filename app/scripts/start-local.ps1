$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$frontendRoot = Join-Path $projectRoot '12_frontend\qiming-chat-vue'
$adminFrontendRoot = Join-Path $projectRoot '12_frontend\qiming-admin'
$backendRoot = Join-Path $projectRoot '13_backend_api'
$srcRoot = Join-Path $projectRoot '11_src'
$dockerBin = 'C:\Program Files\Docker\Docker\resources\bin'

Write-Host '[0/5] Cleaning stale local dev processes...' -ForegroundColor Cyan
powershell -ExecutionPolicy Bypass -File (Join-Path $projectRoot 'scripts\stop-local.ps1')

Write-Host '[1/5] Resolving local tool paths...' -ForegroundColor Cyan
$extraPathParts = @()
foreach ($path in @($dockerBin)) {
  if (Test-Path -LiteralPath $path) {
    $extraPathParts += $path
  }
}
$extraPath = ($extraPathParts -join ';')
$devPath = if ($extraPath) { "$extraPath;$env:PATH" } else { $env:PATH }

$pnpmCommand = 'pnpm'

Write-Host '[2/5] Opening backend dev window...' -ForegroundColor Cyan
$backendCommand = @"
`$env:PATH = '$devPath'
`$env:PYTHONPATH = '$srcRoot;$backendRoot'
`$env:QIMING_PROJECT_ROOT = '$projectRoot'
Set-Location '$projectRoot'
python -m uvicorn app.main:app --app-dir '13_backend_api' --host 127.0.0.1 --port 8000 --reload
"@
Start-Process powershell -ArgumentList @('-NoExit', '-Command', $backendCommand)

Write-Host '[3/5] Opening Vue/PWA frontend dev window...' -ForegroundColor Cyan
$frontendCommand = @"
`$env:PATH = '$devPath'
`$env:VITE_DEV_PROXY_TARGET = 'http://127.0.0.1:8000'
Set-Location '$frontendRoot'
if (-not (Test-Path -LiteralPath 'node_modules')) {
  & '$pnpmCommand' install
}
& '$pnpmCommand' dev --host 127.0.0.1 --port 5173
"@
Start-Process powershell -ArgumentList @('-NoExit', '-Command', $frontendCommand)

Write-Host '[4/5] Opening admin frontend dev window...' -ForegroundColor Cyan
$adminFrontendCommand = @"
`$env:PATH = '$devPath'
`$env:VITE_DEV_PROXY_TARGET = 'http://127.0.0.1:8000'
Set-Location '$adminFrontendRoot'
if (-not (Test-Path -LiteralPath 'node_modules')) {
  & '$pnpmCommand' install
}
& '$pnpmCommand' dev --host 127.0.0.1 --port 5174
"@
Start-Process powershell -ArgumentList @('-NoExit', '-Command', $adminFrontendCommand)

Write-Host '[5/5] Launch commands sent.' -ForegroundColor Cyan
Write-Host 'Backend: http://127.0.0.1:8000/api/health' -ForegroundColor Green
Write-Host 'Frontend: http://127.0.0.1:5173' -ForegroundColor Green
Write-Host 'Admin: http://127.0.0.1:5174' -ForegroundColor Green
Write-Host 'If the frontend opens before backend is ready, refresh once after a few seconds.' -ForegroundColor DarkYellow
