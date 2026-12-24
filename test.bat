@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & pause & exit /b 1)
".venv\Scripts\python.exe" -m unittest -v test_engine test_ui test_ocr test_pipeline test_ollama_recovery test_repair_subtitles test_context_review test_manual_subtitles test_video_review
if errorlevel 1 (echo TEST FAILED & pause & exit /b 1)
".venv\Scripts\python.exe" check_audio_decode.py
if errorlevel 1 (echo AUDIO DECODER TEST FAILED & pause & exit /b 1)
echo Tests completed. Offline integration uses test doubles for AI; audio decoder probe uses real dependencies.
pause
