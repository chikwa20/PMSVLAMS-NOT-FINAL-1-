@echo off
cd /d "%~dp0"
if not exist "backend\app.py" (
  echo ERROR: backend\app.py was not found. Run this file from a complete copy of the project.
  pause
  exit /b 2
)
py -3 -c "import flask, qrcode" >nul 2>&1
if errorlevel 1 (
  echo Project packages are missing. Installing from requirements.txt...
  py -3 -m pip install -r requirements.txt
  if errorlevel 1 (
    echo ERROR: Package installation failed. Run setup.bat while connected to the internet, then try again.
    pause
    exit /b 4
  )
)
py -3 -m backend.app
