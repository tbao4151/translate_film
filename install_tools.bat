@echo off
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
cd /d "%~dp0" || exit /b 1
set "result=0"

echo [1/3] Windows runtime, Python and FFmpeg
reg query "HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" /v Installed /reg:64 2>nul | findstr /r /c:"REG_DWORD *0x1$" >nul
if errorlevel 1 (
  call :winget Microsoft.VCRedist.2015+.x64 || goto fail
)
call :find_python
if errorlevel 1 (
  call :winget Python.Python.3.12 || goto fail
  call :find_python || goto refresh
)
call :ffmpeg_ready
if errorlevel 1 (
  call :winget Gyan.FFmpeg || goto fail
  call :add_portable Gyan.FFmpeg ffplay.exe
  call :ffmpeg_ready || goto refresh
)

echo [2/3] Deno for YouTube and Ollama for local translation
call :add_portable DenoLand.Deno deno.exe
call :ensure_tool deno DenoLand.Deno || set "result=1"
call :add_path "%LOCALAPPDATA%\Programs\Ollama"
call :ensure_tool ollama Ollama.Ollama || set "result=1"

echo [3/3] Python libraries including CPU OCR and OpenCV
call "%~dp0setup.bat" --no-pause || goto fail
if "%result%"=="0" (
  echo Installation complete. Reopen your terminal or VS Code to refresh PATH, then run test.bat or run.bat.
  echo AI model weights are not downloaded here. For Ollama, start it and run: ollama pull qwen2.5:7b
) else (
  echo Local Python setup completed, but Deno or Ollama setup is incomplete. See messages above.
)
goto finish

:find_python
call :add_path "%LOCALAPPDATA%\Programs\Python\Launcher"
call :add_path "%LOCALAPPDATA%\Programs\Python\Python312"
if exist ".venv\Scripts\python.exe" exit /b 0
py -3.12-64 -c "import tkinter" >nul 2>&1 && exit /b 0
py -3.11-64 -c "import tkinter" >nul 2>&1 && exit /b 0
python -c "import struct, sys, tkinter; assert sys.version_info[:2] in ((3, 11), (3, 12)) and struct.calcsize('P') == 8" >nul 2>&1
exit /b %errorlevel%

:ffmpeg_ready
call :add_portable Gyan.FFmpeg ffplay.exe
where "$PATH:ffmpeg.exe" >nul 2>&1 && where "$PATH:ffprobe.exe" >nul 2>&1 && where "$PATH:ffplay.exe" >nul 2>&1
exit /b %errorlevel%

:ensure_tool
where "$PATH:%~1.exe" >nul 2>&1 && exit /b 0
call :winget %~2 || exit /b 1
call :add_portable %~2 %~1.exe
where "$PATH:%~1.exe" >nul 2>&1 && exit /b 0
echo %~1 is not on PATH yet. Reopen your terminal; see README if it is still missing.
exit /b 1

:add_portable
call :add_path "%LOCALAPPDATA%\Microsoft\WinGet\Links"
for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\%~1_*") do (
  for /f "delims=" %%F in ('dir /b /s /a:-d "%%~fD\%~2" 2^>nul') do call :add_path "%%~dpF"
)
exit /b 0

:add_path
if exist "%~1\." set "PATH=%PATH%;%~1"
exit /b 0

:winget
where "$PATH:winget.exe" >nul 2>&1 || (echo Install or update Microsoft App Installer to enable WinGet. See README. & exit /b 1)
winget install --id %~1 --exact --source winget --no-upgrade --accept-package-agreements --accept-source-agreements
set "winget_status=%errorlevel%"
rem 0x8A150061: already installed and --no-upgrade was specified.
if "%winget_status%"=="-1978335135" exit /b 0
if not "%winget_status%"=="0" echo WinGet failed for %~1 ^(exit code %winget_status%^).
exit /b %winget_status%

:refresh
echo Required tools are not visible yet. Reopen the terminal, check PATH and rerun install_tools.bat.
:fail
set "result=1"
echo Installation incomplete. See the error above and README.
:finish
if /i not "%~1"=="--no-pause" pause
exit /b %result%
