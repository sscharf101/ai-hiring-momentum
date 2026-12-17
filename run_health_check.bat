@echo off
cd /d "%~dp0"
call venv\Scripts\activate
python health_check.py
pause
