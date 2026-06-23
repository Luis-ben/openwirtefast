$ErrorActionPreference = "Stop"

Set-Location (Split-Path -Parent $PSScriptRoot)

if (!(Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
}

$pythonCreated = $false
if (Get-Command uv -ErrorAction SilentlyContinue) {
  try {
    uv venv --python 3.12 .venv
    uv pip install --python ".\.venv\Scripts\python.exe" -r ".\backend\requirements.txt"
    $pythonCreated = $true
  } catch {
    Write-Host "uv Python 3.12 setup failed, falling back to py/python."
  }
}

if (-not $pythonCreated) {
  if (Get-Command py -ErrorAction SilentlyContinue) {
    py -3.12 -m venv .venv
  } else {
    python -m venv .venv
  }
  & ".\.venv\Scripts\python.exe" -m ensurepip --upgrade
  & ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
  & ".\.venv\Scripts\pip.exe" install -r ".\backend\requirements.txt"
}

Set-Location ".\frontend"
npm install
