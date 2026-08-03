$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (!(Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
}

if (!(Test-Path ".venv\Scripts\python.exe")) {
  Write-Host "Virtual env not found. Run .\scripts\install.ps1 first."
  exit 1
}

Start-Process powershell -WindowStyle Hidden -ArgumentList @(
  "-NoExit",
  "-Command",
  "cd '$root'; .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8010"
)

Start-Process powershell -WindowStyle Hidden -ArgumentList @(
  "-NoExit",
  "-Command",
  "cd '$root\frontend'; npm run dev"
)

Write-Host "WriteFast backend: http://127.0.0.1:8010/docs"
Write-Host "WriteFast frontend: http://127.0.0.1:5174"
