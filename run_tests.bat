@echo off
rem Runs all tests (no internet needed; nothing is sent anywhere).
cd /d "%~dp0"
set FAILED=
python tests\check_imports_and_names.py
if errorlevel 1 set FAILED=1
python tests\test_model.py
if errorlevel 1 set FAILED=1
python tests\test_window.py
if errorlevel 1 set FAILED=1
if defined FAILED (echo SOME TESTS FAILED) else (echo ALL TESTS PASSED)
pause
