# NoDAW Orchestrator — Windows one-shot install
# powershell -ExecutionPolicy Bypass -File scripts\install-windows.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "[nodaw] installing Orchestrator at $Root" -ForegroundColor Cyan

function Need($cmd, $hint) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
    Write-Error "Missing '$cmd'. $hint"
  }
}

Need git "Install Git from https://git-scm.com"
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $py = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $py = "python" }
else { Write-Error "Python 3.11+ required. https://www.python.org/downloads/" }

Need node "Install Node 20+ from https://nodejs.org"

Write-Host "[nodaw] creating venv"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  & $py -m venv .venv
}
$Python = Join-Path $Root ".venv\Scripts\python.exe"
& $Python -m pip install -q --upgrade pip
Write-Host "[nodaw] pip install packages (translator, engines, agents)"
& $Python -m pip install -q -e "packages/translator[api,dev]" -e "packages/engines[dev]" -e "packages/agents[dev]"

$Runner = if (Get-Command pnpm -ErrorAction SilentlyContinue) { "pnpm" } else { "npm" }
Write-Host "[nodaw] HUD deps via $Runner"
Push-Location apps\hud
& $Runner install
Pop-Location

Write-Host ""
Write-Host "[nodaw] install complete." -ForegroundColor Green
Write-Host "Start stack:"
Write-Host "  powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1"
Write-Host "HUD: http://localhost:3000"
Write-Host "Build Windows EXE:"
Write-Host "  cd desktop; npm install; npm run build:win"
