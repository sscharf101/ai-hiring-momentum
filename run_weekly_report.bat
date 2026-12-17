@echo off
cd /d "%~dp0"
call venv\Scripts\activate
python send_weekly_report.py
pause
