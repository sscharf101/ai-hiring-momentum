@echo off
cd /d "%~dp0"
call venv\Scripts\activate
python -c "from daily_pipeline import run; raise SystemExit(run(send_email=False))"
pause
