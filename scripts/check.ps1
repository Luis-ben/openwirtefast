$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Running backend tests..." -ForegroundColor Cyan
$pytestTemp = Join-Path $root ".pytest-runtime\check-$PID"
& ".\.venv\Scripts\python.exe" -m pytest ".\backend\tests" --basetemp $pytestTemp
if ($LASTEXITCODE -ne 0) {
    Write-Host "Backend tests failed!" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "`nRunning frontend build..." -ForegroundColor Cyan
Set-Location ".\frontend"
npm run build
if ($LASTEXITCODE -ne 0) {
    Write-Host "Frontend build failed!" -ForegroundColor Red
    Set-Location $root
    exit $LASTEXITCODE
}

Set-Location $root
Write-Host "`nAll checks passed!" -ForegroundColor Green
exit 0
