$ErrorActionPreference = "Stop"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python 3.12 is required." }
py -3.12 -m venv .venv-build
& .\.venv-build\Scripts\python.exe -m pip install --upgrade pip
& .\.venv-build\Scripts\pip.exe install -e . pyinstaller
& .\.venv-build\Scripts\pyinstaller.exe --clean --noconfirm --onedir --name KLStayFinderAPI --paths backend backend/launcher.py
Write-Host "Build output: dist\KLStayFinderAPI"
Write-Warning "This is an API executable bundle, not a self-contained desktop product. Configure a reachable PostgreSQL database in .env."
