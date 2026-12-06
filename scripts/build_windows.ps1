$ErrorActionPreference = "Stop"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Python 3.12 is required." }
py -3.12 -m venv .venv-build
& .\.venv-build\Scripts\python.exe -m pip install --upgrade pip
& .\.venv-build\Scripts\pip.exe install -e . pyinstaller
& .\.venv-build\Scripts\pyinstaller.exe --clean --noconfirm --onedir --name KLStayFinderAPI --paths backend --collect-all fastapi --collect-all sqlalchemy --collect-all pydantic_settings -c "from app.main import app; import uvicorn; uvicorn.run(app, host='127.0.0.1', port=8000)" 
Write-Host "Build output: dist\KLStayFinderAPI"
Write-Warning "This is an API executable bundle, not a self-contained desktop product. Configure a reachable PostgreSQL database in .env."
