@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Install Python 3.11 or 3.12 first. & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || py -3.12 -m venv .venv || (echo Python 3.11 or 3.12 is required. & pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
".venv\Scripts\python.exe" check_audio_decode.py || goto fail
where ffmpeg >nul 2>nul || echo FFmpeg not found. Run: winget install --id Gyan.FFmpeg -e
where ffprobe >nul 2>nul || echo ffprobe not found. Reopen terminal after installing FFmpeg.
where deno >nul 2>nul || echo Optional for YouTube: winget install --id DenoLand.Deno -e
 echo Setup finished. Open run.bat to start.
pause
exit /b 0
:fail
echo Setup failed. See the error above.
pause
exit /b 1
