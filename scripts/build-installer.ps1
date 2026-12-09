# Build NoDAW Orchestrator Windows NSIS installer
# Prerequisites: Node 20+, npm; run from repo root
# powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $Root "desktop")

Write-Host "[nodaw] desktop npm install" -ForegroundColor Cyan
npm install
Write-Host "[nodaw] electron-builder --win"
npm run build:win

$dist = Join-Path $Root "dist"
Write-Host ""
Write-Host "[nodaw] installer output in: $dist" -ForegroundColor Green
Get-ChildItem $dist -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $($_.Name)" }
Write-Host "Note: shell launches local Python services; for offline single-EXE see desktop/README.md"
