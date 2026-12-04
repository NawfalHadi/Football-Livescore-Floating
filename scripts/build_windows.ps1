# Build a single standalone FootballFloater.exe on Windows (run from repo root).
# Requires: Python 3.10+, pip install -r requirements.txt pyinstaller
#
# Optional Nuitka (often smaller/faster cold start):
#   pip install nuitka ordered-set zstandard
#   python -m nuitka --onefile --enable-plugin=tk-inter --windows-disable-console `
#     --output-dir=dist-nuitka --output-filename=FootballFloater.exe --assume-yes-for-downloads main.py

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --clean --noconfirm football_floater.spec

$exe = Join-Path "dist" "FootballFloater.exe"
Write-Host "Built standalone executable: $exe"
Write-Host "Upload FootballFloater.exe directly to GitHub Releases (no _internal folder needed)."
