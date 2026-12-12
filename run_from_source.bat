@echo off
rem Starts JSON Builder without building an exe. Needs Python 3.10 or later with wxPython
rem (python -m pip install wxPython accessible-output2). Works from any folder, also from a shortcut.
python "%~dp0app.py" %*
if errorlevel 1 pause
