@echo off
rem Starts the application and opens it in the browser.
title Early Flood Risk Prediction
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\floodrisk\venv\Scripts\python.exe"

if not exist "%PY%" goto setup_needed
if not exist "frontend\dist\index.html" goto setup_needed
if not exist "models\bundle.joblib" goto setup_needed

"%PY%" run.py --open
if errorlevel 1 goto failed
exit /b 0

:setup_needed
echo The project is not set up yet. Run this once in PowerShell, from this folder:
echo.
echo     powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
echo.
pause
exit /b 1

:failed
echo.
echo The application stopped with an error. See the messages above.
pause
exit /b 1
