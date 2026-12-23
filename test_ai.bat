@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & pause & exit /b 1)
if "%~1"=="" (
  echo Drag a local Mandarin video onto test_ai.bat to test the first 30 seconds.
  echo For a different starting time, see README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" smoke_ai.py "%~1"
pause
