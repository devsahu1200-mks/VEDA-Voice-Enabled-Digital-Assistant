@echo off
REM Double-click to start Veda. Edit the next line if your virtual environment lives somewhere else.
cd /d "%~dp0"
call C:\venvs\veda\Scripts\activate
python run_veda.py
if errorlevel 1 pause
