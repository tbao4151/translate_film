@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & pause & exit /b 1)
".venv\Scripts\python.exe" -m unittest -v test_engine test_ui
if errorlevel 1 (echo TEST FAILED & pause & exit /b 1)
echo Tests completed. Offline integration uses test doubles for AI.
pause
