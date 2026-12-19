@echo off
setlocal
cd /d "%~dp0"

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env. Add your Gemini API key to GEMINI_API_KEY, then run this launcher again.
  notepad ".env"
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (echo Could not create the Python environment.& pause & exit /b 1)
)

set "PYTHON=.venv\Scripts\python.exe"
%PYTHON% -c "import fastapi, uvicorn, dotenv, google.genai, emotiefflib.facial_analysis" >nul 2>&1
if errorlevel 1 (
  echo Installing this app's dependencies...
  %PYTHON% -m pip install -r requirements.txt
  if errorlevel 1 (echo Dependency installation failed.& pause & exit /b 1)
)

%PYTHON% -c "import os; from dotenv import load_dotenv; load_dotenv('.env'); key=os.getenv('GEMINI_API_KEY','').strip(); raise SystemExit(0 if key and 'add_your' not in key.lower() else 1)"
if errorlevel 1 (
  echo Add your Gemini API key in this folder's .env file, then run this launcher again.
  notepad ".env"
  pause
  exit /b 1
)

%PYTHON% server.py
pause
