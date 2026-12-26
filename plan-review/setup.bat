@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -m venv .venv || (echo Python 3.11+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
.venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b 1)
echo Done. Open planreview.cmd to use the program.
pause
