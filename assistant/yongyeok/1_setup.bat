@echo off
cd /d "%~dp0"
py -3 -m venv .venv || goto fail
.venv\Scripts\python -m pip install sherpa-onnx av numpy lxml openpyxl holidays || goto fail
.venv\Scripts\python scripts\transcribe.py setup || goto fail
if not exist recordings mkdir recordings
echo DONE. Next: run 2_watch.bat
pause
exit /b 0
:fail
echo FAILED. Check Python 3.10+ and the company network.
pause
exit /b 1
