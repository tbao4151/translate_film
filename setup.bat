@echo off
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  call :create_venv || goto fail
)
set "python=.venv\Scripts\python.exe"
"%python%" -I -c "import struct, sys, tkinter; assert sys.version_info[:2] in ((3, 11), (3, 12)) and struct.calcsize('P') == 8, 'Python 3.11 or 3.12 x64 required'" || goto fail
"%python%" -I -m pip install -r requirements.txt || goto fail
"%python%" -I -m pip check || goto fail
"%python%" -I check_audio_decode.py || goto fail
"%python%" -I -c "import cv2, onnxruntime, rapidocr; cv2.QRCodeDetector(); print('OpenCV ' + cv2.__version__ + ' QR and CPU OCR imports OK')" || goto fail
where "$PATH:ffmpeg.exe" >nul 2>nul || echo FFmpeg not on PATH. Run install_tools.bat.
where "$PATH:ffprobe.exe" >nul 2>nul || echo ffprobe not on PATH. Run install_tools.bat.
where "$PATH:ffplay.exe" >nul 2>nul || echo ffplay not on PATH. Needed to listen to a voice sample.
where "$PATH:deno.exe" >nul 2>nul || echo Deno not on PATH. Needed for YouTube support.
echo Python setup finished. Open run.bat to start.
if /i not "%~1"=="--no-pause" pause
exit /b 0

:create_venv
py -3.12-64 -m venv .venv && exit /b 0
py -3.11-64 -m venv .venv && exit /b 0
python -c "import struct, sys, tkinter; assert sys.version_info[:2] in ((3, 11), (3, 12)) and struct.calcsize('P') == 8" && python -m venv .venv && exit /b 0
echo Install Python 3.11 or 3.12 x64 with Tk, or run install_tools.bat.
exit /b 1

:fail
echo Setup failed. See the error above. If .venv uses a different Python, rename it and run setup again.
if /i not "%~1"=="--no-pause" pause
exit /b 1
