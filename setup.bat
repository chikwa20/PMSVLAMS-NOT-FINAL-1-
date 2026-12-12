@echo off
setlocal
cd /d "%~dp0"

if not exist "backend\app.py" (
  echo ERROR: backend\app.py was not found.
  echo Run setup.bat from a complete copy of the project folder.
  pause
  exit /b 2
)

if not exist "requirements.txt" (
  echo ERROR: requirements.txt was not found.
  echo Run setup.bat from a complete copy of the project folder.
  pause
  exit /b 2
)

py -3 --version >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python 3 was not found. Install Python 3.10 or newer and enable the Python Launcher, then run this command again.
  pause
  exit /b 3
)

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python 3.10 or newer is required. Install a supported Python version and run this command again.
  pause
  exit /b 3
)

echo Installing project dependencies...
py -3 -m pip install -r requirements.txt
if errorlevel 1 (
  echo ERROR: Dependency installation failed. Check your internet connection and try again.
  pause
  exit /b 4
)

echo.
echo Setup complete. Start the system with: run.bat
exit /b 0
