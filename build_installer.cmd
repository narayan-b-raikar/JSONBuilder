@echo off
REM ------------------------------------------------------------
REM  Makes the installer  installer\output\JSONBuilder-Setup-<version>.exe
REM  with NSIS (https://nsis.sourceforge.io, version 3).
REM
REM  build_installer.cmd                builds the program first (build_exe.bat), then the installer
REM  build_installer.cmd nobuild        only makes the installer from the existing dist\JSONBuilder folder
REM  build_installer.cmd nopip          builds without updating the Python packages (no internet needed)
REM  build_installer.cmd nopause        no "press a key" at the end
REM  The words can be combined, for example: build_installer.cmd nopip nopause
REM
REM  The version number is read from jsb\__init__.py (VERSION = "1.0.0").
REM  The settings in dist\JSONBuilder\data are never put into the installer.
REM ------------------------------------------------------------
setlocal EnableExtensions
cd /d "%~dp0"
set "NOBUILD="
set "NOPIP="
set "NOPAUSE="
for %%A in (%*) do (
    if /i "%%~A"=="nobuild" set "NOBUILD=1"
    if /i "%%~A"=="nopip" set "NOPIP=nopip"
    if /i "%%~A"=="nopause" set "NOPAUSE=1"
)

if not defined NOBUILD (
    call "%~dp0build_exe.bat" %NOPIP% nopause
    if errorlevel 1 goto :fail
)

if not exist "dist\JSONBuilder\JSONBuilder.exe" (
    echo dist\JSONBuilder\JSONBuilder.exe is missing. Run build_exe.bat first.
    goto :fail
)
if not exist "LICENSE" (
    echo The LICENSE file is missing in this folder.
    goto :fail
)

REM ---- find makensis.exe ----
set "MAKENSIS="
for /f "delims=" %%M in ('where makensis.exe 2^>nul') do if not defined MAKENSIS set "MAKENSIS=%%M"
if not defined MAKENSIS if exist "%ProgramFiles(x86)%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles(x86)%\NSIS\makensis.exe"
if not defined MAKENSIS if exist "%ProgramFiles%\NSIS\makensis.exe" set "MAKENSIS=%ProgramFiles%\NSIS\makensis.exe"
if not defined MAKENSIS (
    echo NSIS was not found. Install NSIS 3 from https://nsis.sourceforge.io and run this again.
    goto :fail
)

REM ---- read the version ----
REM jsb\__init__.py has the line   VERSION = "1.0.0"
set "VERSION="
for /f "tokens=2 delims==" %%V in ('findstr /b /c:"VERSION" jsb\__init__.py') do set "VERSION=%%V"
if not defined VERSION goto :noversion
set "VERSION=%VERSION: =%"
set "VERSION=%VERSION:"=%"
:noversion
if not defined VERSION (
    echo Could not read VERSION from jsb\__init__.py
    goto :fail
)

REM ---- sign the program (only when a certificate is set, see SIGNING.md) ----
call "%~dp0sign.cmd" "dist\JSONBuilder\JSONBuilder.exe"
if errorlevel 1 goto :fail

echo.
echo Making the installer for version %VERSION% ...
"%MAKENSIS%" /V2 /DVERSION=%VERSION% "installer\JSONBuilder.nsi"
if errorlevel 1 goto :fail
call "%~dp0sign.cmd" "installer\output\JSONBuilder-Setup-%VERSION%.exe"
if errorlevel 1 goto :fail

echo.
echo Installer finished: installer\output\JSONBuilder-Setup-%VERSION%.exe
if not defined NOPAUSE pause
exit /b 0

:fail
echo.
echo Making the installer failed. Read the messages above.
if not defined NOPAUSE pause
exit /b 1
