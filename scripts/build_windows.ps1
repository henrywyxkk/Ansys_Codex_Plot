param(
    [switch]$Clean,
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if ($Clean) {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue build, dist
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $PythonExe -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip uninstall -y PySide6 PySide6_Addons PySide6_Essentials shiboken6 | Out-Null
.\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --windowed `
    --onefile `
    --name MaxwellPlotter `
    --collect-all matplotlib `
    --hidden-import pandas `
    --hidden-import numpy `
    --exclude-module PySide6 `
    --exclude-module shiboken6 `
    --add-data "maxwell_plotter;maxwell_plotter" `
    maxwell_plotter\__main__.py

Write-Host "Built: $Root\dist\MaxwellPlotter.exe"
