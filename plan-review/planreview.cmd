@echo off
chcp 65001 >nul
if "%~1"=="" (
  cd /d "%~dp0"
  echo Usage: planreview site "name" "address"   /  planreview -h
  cmd /k
  exit /b
)
set "PYTHONPATH=%~dp0"
set "PYTHONUTF8=1"
"%~dp0.venv\Scripts\python" -m planreview --home "%~dp0plan-data" %*
