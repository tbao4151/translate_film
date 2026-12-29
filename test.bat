@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run setup.bat first. & pause & exit /b 1)
".venv\Scripts\python.exe" -X utf8 -m unittest -v test_engine test_ui test_ocr test_pipeline test_ollama_recovery test_repair_subtitles test_context_review test_cloud_ai test_manual_subtitles test_video_review test_video_cleanup_plan test_video_cleanup_scan test_video_cleanup_render test_video_dubbing test_video_dub_timeline test_video_dub_export test_video_dub_ui test_editor_handoff test_concat_dubbing test_video_edit_project test_video_edit_keyframes test_video_edit_ui test_video_edit_export test_video_edit_audio test_video_edit_voice
if errorlevel 1 (echo TEST FAILED & pause & exit /b 1)
".venv\Scripts\python.exe" -X utf8 check_audio_decode.py
if errorlevel 1 (echo AUDIO DECODER TEST FAILED & pause & exit /b 1)
echo Tests completed. Offline integration uses test doubles for AI; audio decoder probe uses real dependencies.
pause
