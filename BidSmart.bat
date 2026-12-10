@echo off
rem Starts BidSmart and opens it in the web browser.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo BidSmart is not installed yet. Run setup.bat first.
    pause
    exit /b 1
)
if not exist ".env" (
    echo The .env file with the keys is missing from this folder.
    pause
    exit /b 1
)

echo BidSmart is starting. Keep this window open while you use it; close it to stop.
".venv\Scripts\python.exe" -m streamlit run app.py
if errorlevel 1 pause
