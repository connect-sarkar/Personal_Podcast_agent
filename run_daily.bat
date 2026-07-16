@echo off
REM Fired daily by Windows Task Scheduler. Register/re-time with: python schedule.py
cd /d "%~dp0"
call venv\Scripts\activate.bat
python main.py >> state\run.log 2>&1
