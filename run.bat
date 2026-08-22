@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creating virtual environment...
  py -3.13 -m venv .venv
  .venv\Scripts\python.exe -m pip install -q -r requirements.txt
)
echo.
echo   AarogyaQ running at http://127.0.0.1:8000
echo.
start http://127.0.0.1:8000
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
