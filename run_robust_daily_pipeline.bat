@echo off
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" "%~dp0robust_pipeline.py" >> "%~dp0data\scheduled_task.log" 2>&1
