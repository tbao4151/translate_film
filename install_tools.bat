@echo off
setlocal
where winget >nul 2>nul || (echo Install Windows App Installer, or follow README. & pause & exit /b 1)
where ffmpeg >nul 2>nul || winget install --id Gyan.FFmpeg -e
where deno >nul 2>nul || winget install --id DenoLand.Deno -e
echo Close this window and reopen setup.bat to refresh PATH.
pause
