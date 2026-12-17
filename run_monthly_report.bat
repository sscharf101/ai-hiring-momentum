@echo off
cd /d "%~dp0"
call venv\Scripts\activate
python send_monthly_report.py
pause
