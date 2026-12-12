@echo off
rem ======================================================================
rem  sign.cmd - signs programs and installers with your code signing
rem  certificate (Authenticode, SHA-256, with a time stamp).
rem
rem    sign.cmd file.exe [more files ...]      wildcards work: bin\*.dll
rem
rem  The certificate comes from Windows environment variables. Set them once
rem  for all your programs (System Properties, Environment Variables):
rem    CODESIGN_SHA1       thumbprint of a certificate in the Windows store,
rem                        on a USB token or in a cloud (Certum SimplySign)
rem  or
rem    CODESIGN_PFX        path of a .pfx certificate file
rem    CODESIGN_PASSWORD   its password
rem  Optional:
rem    CODESIGN_TIMESTAMP  time stamp server (default http://timestamp.digicert.com,
rem                        for Certum: http://time.certum.pl)
rem
rem  Without a certificate nothing is signed and the build goes on (exit code 0).
rem  A file that does not exist is skipped with a note.
rem  Free signing on GitHub (SignPath Foundation): see SIGNING.md.
rem ======================================================================
setlocal EnableExtensions EnableDelayedExpansion
if "%~1"=="" (
    echo Usage: sign.cmd file.exe [more files]
    exit /b 2
)
if not defined CODESIGN_SHA1 if not defined CODESIGN_PFX (
    echo Not signed: no certificate set ^(CODESIGN_SHA1 or CODESIGN_PFX, see SIGNING.md^).
    exit /b 0
)

set "SIGNTOOL="
for %%X in (signtool.exe) do set "SIGNTOOL=%%~$PATH:X"
if not defined SIGNTOOL (
    for /f "delims=" %%S in ('dir /b /s "%ProgramFiles(x86)%\Windows Kits\10\bin\signtool.exe" 2^>nul ^| findstr /i "\\x64\\"') do set "SIGNTOOL=%%S"
)
if not defined SIGNTOOL (
    echo signtool.exe was not found. Install the Windows SDK and tick only
    echo "Windows SDK Signing Tools for Desktop Apps". See SIGNING.md.
    exit /b 1
)
if not defined CODESIGN_TIMESTAMP set "CODESIGN_TIMESTAMP=http://timestamp.digicert.com"

for %%F in (%*) do (
    if not exist "%%~F" (
        echo Skipped, not found: %%~F
    ) else (
        if defined CODESIGN_SHA1 (
            "!SIGNTOOL!" sign /sha1 !CODESIGN_SHA1! /fd SHA256 /tr "!CODESIGN_TIMESTAMP!" /td SHA256 "%%~F"
        ) else (
            "!SIGNTOOL!" sign /f "!CODESIGN_PFX!" /p "!CODESIGN_PASSWORD!" /fd SHA256 /tr "!CODESIGN_TIMESTAMP!" /td SHA256 "%%~F"
        )
        if errorlevel 1 (
            echo Signing failed: %%~F
            exit /b 1
        )
        echo Signed: %%~nxF
    )
)
exit /b 0
