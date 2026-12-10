@echo off
rem Installs BidSmart in this folder. Safe to run again.
setlocal
cd /d "%~dp0"

py -3.12 -c "import sys" >nul 2>&1
if errorlevel 1 (
    echo Python 3.12 is not installed.
    echo Get the "Windows installer (64-bit)" for Python 3.12 from
    echo https://www.python.org/downloads/windows/
    echo Install it, then run this file again.
    goto failed
)

if not exist ".venv\Scripts\python.exe" (
    echo Preparing Python...
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
)

echo Installing the parts BidSmart needs. This takes a few minutes...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.lock
if errorlevel 1 goto failed

echo Installing the browser used for AutoTrader...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto failed

echo Checking that Windows allows everything to run...
".venv\Scripts\python.exe" -c "import numpy, pandas, pyarrow, streamlit, playwright.sync_api, langgraph.graph, openpyxl, yaml, httpx, dotenv"
if errorlevel 1 (
    echo Windows blocked part of the install. Send a photo of this window to your supplier.
    goto failed
)

if not defined BIDSMART_NO_SHORTCUT (
    powershell -NoProfile -Command "$here = (Get-Location).Path; $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'BidSmart.lnk')); $link.TargetPath = Join-Path $here 'BidSmart.bat'; $link.WorkingDirectory = $here; $link.Save()"
)

echo.
echo BidSmart is installed.
if not exist ".env" echo One thing left: copy the .env file with the keys into this folder.
if not defined BIDSMART_NO_PAUSE pause
exit /b 0

:failed
echo.
echo BidSmart was NOT installed.
if not defined BIDSMART_NO_PAUSE pause
exit /b 1
