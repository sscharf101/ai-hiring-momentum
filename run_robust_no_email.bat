@echo off
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" -c "from robust_pipeline import run; raise SystemExit(run(send_scheduled_email=False))"
exit /b %errorlevel%
