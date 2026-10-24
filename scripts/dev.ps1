# Start the local stack on Windows: translator :8710, agents :8720 (dry run), HUD :3000.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 [-Prod]
# Ctrl+C stops everything.
param([switch]$Prod)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
  Write-Host "[dev] creating .venv"
  $py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
  & $py -m venv .venv
}
$Bin = Join-Path $Root ".venv\Scripts"
$Python = Join-Path $Bin "python.exe"

if (-not (Test-Path (Join-Path $Bin "nodaw-agents.exe")) -or -not (Test-Path (Join-Path $Bin "nodaw-translator-api.exe"))) {
  Write-Host "[dev] installing Python packages (editable)"
  & $Python -m pip install -q --upgrade pip
  & $Python -m pip install -q -e "packages/translator[api,dev]" -e "packages/engines[dev]" -e "packages/agents[dev]"
}

$Runner = if (Get-Command pnpm -ErrorAction SilentlyContinue) { "pnpm" } else { "npm" }
if (-not (Test-Path "apps\hud\node_modules")) {
  Write-Host "[dev] installing HUD dependencies"
  Push-Location apps\hud; & $Runner install; Pop-Location
}

if (-not (Test-Path "fixtures\demo.flp")) { & (Join-Path $Bin "nodaw-translate.exe") demo-flp fixtures\demo.flp }

foreach ($port in 8710, 8720, 3000) {
  if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Error "[dev] port $port is already in use. Stop that process first."
  }
}

if (-not $env:NODAW_HOST) { $env:NODAW_HOST = "127.0.0.1" }
if (-not $env:NODAW_DRY_RUN) { $env:NODAW_DRY_RUN = "1" }

$procs = @()
$procs += Start-Process -FilePath (Join-Path $Bin "nodaw-translator-api.exe") -NoNewWindow -PassThru
$procs += Start-Process -FilePath (Join-Path $Bin "nodaw-agents.exe") -ArgumentList "serve" -NoNewWindow -PassThru
$hudCmd = if ($Prod) { "$Runner run build && $Runner run start" } else { "$Runner run dev" }
$procs += Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $hudCmd -WorkingDirectory (Join-Path $Root "apps\hud") -NoNewWindow -PassThru

Write-Host "[dev] translator http://127.0.0.1:8710/api/health"
Write-Host "[dev] agents     http://127.0.0.1:8720/api/health  (dry run: $env:NODAW_DRY_RUN)"
Write-Host "[dev] HUD        http://localhost:3000"

try {
  while ($true) { Start-Sleep -Seconds 1 }
} finally {
  Write-Host "[dev] stopping"
  foreach ($p in $procs) {
    if ($p -and -not $p.HasExited) { & taskkill /PID $p.Id /T /F | Out-Null }
  }
}
