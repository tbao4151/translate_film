@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-ocr-gpu\Scripts\python.exe" (
  py -3.12 -m venv .venv-ocr-gpu || py -3.11 -m venv .venv-ocr-gpu || goto fail
)
".venv-ocr-gpu\Scripts\python.exe" -m pip install --upgrade pip || goto fail
".venv-ocr-gpu\Scripts\python.exe" -m pip install -r requirements-ocr-gpu.txt || goto fail
".venv-ocr-gpu\Scripts\python.exe" -m pip check || goto fail
".venv-ocr-gpu\Scripts\python.exe" -X utf8 check_ocr_gpu.py || goto fail
echo GPU OCR probe passed. Main .venv was not changed.
pause
exit /b 0
:fail
echo GPU OCR setup or real model probe failed. Main .venv remains usable with CPU OCR.
pause
exit /b 1
