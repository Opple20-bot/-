@echo off
cd /d "%~dp0"
echo Put recordings into the "recordings" folder. Close this window to stop.
.venv\Scripts\python -X utf8 scripts\transcribe.py watch recordings
pause
