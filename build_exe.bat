@echo off
rem Builds the portable program in dist\JSONBuilder\ (JSONBuilder.exe and its files).
rem Needs Python 3.10 or later (python.org) with "Add python.exe to PATH" ticked.
rem Usage from cmd:  build_exe.bat           (installs or updates wxPython, PyInstaller and accessible-output2 first)
rem                  build_exe.bat nopip     (skips that step, for example without internet)
rem                  build_exe.bat nopause   (no "press a key" at the end; used by build_installer.cmd)
rem The words can be combined, for example: build_exe.bat nopip nopause
rem PyInstaller empties dist\JSONBuilder. Its "data" folder (your settings) is kept safe and put back.
setlocal EnableExtensions
cd /d "%~dp0"
set "NOPIP="
set "NOPAUSE="
for %%A in (%*) do (
  if /i "%%~A"=="nopip" set "NOPIP=1"
  if /i "%%~A"=="nopause" set "NOPAUSE=1"
)
set "BACKUP=%~dp0build\data-backup"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10 or later from python.org and tick "Add python.exe to PATH".
  goto fail
)
if not defined NOPIP (
  python -m pip install --upgrade wxPython pyinstaller accessible-output2
  if errorlevel 1 (
    echo Installing the Python packages failed. Check the internet connection, or run: build_exe.bat nopip
    goto fail
  )
)

rem ---- keep the settings of the portable folder ----
if exist "dist\JSONBuilder\data\" (
  if exist "%BACKUP%\" rmdir /s /q "%BACKUP%"
  xcopy "dist\JSONBuilder\data" "%BACKUP%\" /e /i /h /y /q >nul
  if errorlevel 1 (
    echo Could not copy dist\JSONBuilder\data to a safe place. Nothing was built.
    goto fail
  )
  echo Your settings in dist\JSONBuilder\data are kept safe during the build.
)

python -m PyInstaller --noconfirm --clean JSONBuilder.spec
set "BUILDERROR=%errorlevel%"

rem ---- put the settings back, also when the build failed ----
if exist "%BACKUP%\" (
  if not exist "dist\JSONBuilder\" mkdir "dist\JSONBuilder"
  xcopy "%BACKUP%" "dist\JSONBuilder\data\" /e /i /h /y /q >nul
  if errorlevel 1 (
    echo Could not put your settings back. They are in %BACKUP%
    goto fail
  )
  rmdir /s /q "%BACKUP%"
  echo Your settings were put back in dist\JSONBuilder\data.
)

if not "%BUILDERROR%"=="0" (
  echo PyInstaller reported an error. Read the lines above.
  goto fail
)
if not exist "dist\JSONBuilder\JSONBuilder.exe" (
  echo dist\JSONBuilder\JSONBuilder.exe was not made. Read the lines above.
  goto fail
)
echo.
echo Done. The portable program is the folder dist\JSONBuilder. Copy the whole folder anywhere, for example to a USB stick.
echo Settings are kept in its "data" folder, made at the first start.
echo Optional: copy nvdaControllerClient64.dll (from NV Access) next to JSONBuilder.exe for NVDA speech without accessible-output2.
echo To make an installer instead, run build_installer.cmd.
if not defined NOPAUSE pause
exit /b 0
:fail
if not defined NOPAUSE pause
exit /b 1
