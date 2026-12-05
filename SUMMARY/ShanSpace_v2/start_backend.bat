@echo off
REM Run from the folder that contains the "backend" folder. Activate your Python env first (e.g. conda activate shanspace).
set SHANSPACE_ROOT=X:\ShanSpace
cd /d "%~dp0backend"
python -m uvicorn main:app --host 127.0.0.1 --port 8000
