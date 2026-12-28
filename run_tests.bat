@echo off
rem Runs all tests (no internet needed; nothing is sent anywhere).
rem The full output goes to test_output.txt in this folder; this window shows only the result.
if "%~1"=="__logged" goto :tests
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
call "%~f0" __logged > "%~dp0test_output.txt" 2>&1
set "RESULT=%errorlevel%"
echo.
if "%RESULT%"=="0" (echo ALL TESTS PASSED) else (echo SOME TESTS FAILED & findstr /b /c:"FAILED:" "%~dp0test_output.txt")
echo The full output is in test_output.txt.
pause
exit /b %RESULT%

:tests
cd /d "%~dp0"
set FAILED=
call :run tests\check_imports_and_names.py
call :run tests\test_model.py
call :run tests\test_window.py
call :run tests\test_context_menus.py
if defined FAILED exit /b 1
exit /b 0

:run
echo.
echo ===== %~1
python %1
if errorlevel 1 (echo FAILED: %~1& set FAILED=1)
exit /b 0
