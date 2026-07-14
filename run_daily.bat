@echo off
REM Fired by Windows Task Scheduler at 09:45 IST. See README for registration.
cd /d "%~dp0"
call venv\Scripts\activate.bat
python main.py >> state\run.log 2>&1
