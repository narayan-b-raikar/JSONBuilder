; JSON Builder installer, for NSIS 3 (https://nsis.sourceforge.io).
;
; Do not compile this by hand: run build_installer.cmd in the project folder.
; It builds the program, reads the version from jsb\__init__.py and calls
;     makensis /DVERSION=x.y.z installer\JSONBuilder.nsi
; The installer is written to installer\output\
;
; The program is installed for the current user only, so no administrator rights are
; needed: %LOCALAPPDATA%\Programs\JSON Builder
; Settings are kept in the "data" folder next to the program. The installer never copies a data
; folder from the build, and the uninstaller never deletes it.

Unicode true
SetCompressor /SOLID lzma
ManifestDPIAware true
RequestExecutionLevel user

!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!define APPNAME   "JSON Builder"
!define EXENAME   "JSONBuilder.exe"
!define PUBLISHER "Computer Access group"
!define DISTDIR   "..\dist\JSONBuilder"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\JSONBuilder"

!system 'if not exist "output" mkdir "output"'

Name "${APPNAME}"
OutFile "output\JSONBuilder-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
InstallDirRegKey HKCU "${UNINSTKEY}" "InstallLocation"
BrandingText "${APPNAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=0 "ProductName" "${APPNAME}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "FileDescription" "${APPNAME} Setup"
VIAddVersionKey /LANG=0 "CompanyName" "${PUBLISHER}"
VIAddVersionKey /LANG=0 "LegalCopyright" "GNU General Public License version 3"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!define MUI_ABORTWARNING
!define MUI_COMPONENTSPAGE_NODESC
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXENAME}"
!define MUI_FINISHPAGE_RUN_TEXT "$(RunNow)"

!insertmacro MUI_PAGE_WELCOME
; GPL-3.0 asks for no agreement, so the page only shows the license with a Next button
!define MUI_LICENSEPAGE_BUTTON "$(^NextBtn)"
!define MUI_LICENSEPAGE_TEXT_BOTTOM " "
!insertmacro MUI_PAGE_LICENSE "..\LICENSE"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

; The installer screens are in English.
!insertmacro MUI_LANGUAGE "English"

LangString SecProgram   ${LANG_ENGLISH} "JSON Builder (required)"
LangString SecDesktop   ${LANG_ENGLISH} "Desktop shortcut"
LangString RunNow       ${LANG_ENGLISH} "Start JSON Builder now"
LangString CloseApp     ${LANG_ENGLISH} "JSON Builder is running. Close it (Alt+F4 in its main window), then press Retry."
LangString Need64       ${LANG_ENGLISH} "JSON Builder needs 64-bit Windows."
LangString DataKept     ${LANG_ENGLISH} "Your settings in the data folder were not removed."

; ---------------------------------------------------------------------------
; Ask the person to close the program if it is running (its main window title is the program name).
!macro WAIT_FOR_CLOSE UN
Function ${UN}WaitForClose
  retry:
    System::Call 'user32::FindWindowW(p 0, w "${APPNAME}") p .r0'
    ${If} $0 P<> 0
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(CloseApp)" /SD IDCANCEL IDRETRY retry
      Abort
    ${EndIf}
FunctionEnd
!macroend
!insertmacro WAIT_FOR_CLOSE ""
!insertmacro WAIT_FOR_CLOSE "un."

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "$(Need64)" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function un.onInit
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd

; ---------------------------------------------------------------------------
Section "$(SecProgram)" SecMain
  SectionIn RO
  Call WaitForClose
  SetShellVarContext current
  SetOutPath "$INSTDIR"

  ; files of an older version are removed first, so nothing stale is left (the data folder is kept)
  ${If} ${FileExists} "$INSTDIR\${EXENAME}"
    RMDir /r "$INSTDIR\_internal"
    RMDir /r "$INSTDIR\locale"
  ${EndIf}
  ; Only the program's files. The build's own data folder (settings of the person who built it)
  ; is never put into the installer.
  File "${DISTDIR}\${EXENAME}"
  File /nonfatal "${DISTDIR}\README.md"
  File /r "${DISTDIR}\_internal"
  File /nonfatal /r "${DISTDIR}\locale"
  File "/oname=LICENSE.txt" "..\LICENSE"

  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\${EXENAME}"

  WriteRegStr   HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr   HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr   HKCU "${UNINSTKEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr   HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\${EXENAME}"
  WriteRegStr   HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr   HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr   HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
SectionEnd

Section "$(SecDesktop)" SecDesktop
  SetShellVarContext current
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXENAME}"
SectionEnd

Section "-size"
  ; the size shown in Settings, Apps
  SectionGetSize ${SecMain} $0
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" $0
SectionEnd

; ---------------------------------------------------------------------------
Section "Uninstall"
  Call un.WaitForClose
  SetShellVarContext current
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  Delete "$DESKTOP\${APPNAME}.lnk"
  DeleteRegKey HKCU "${UNINSTKEY}"

  ; only the program's own files; never a recursive delete of the whole folder, so "data" stays
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\locale"
  Delete "$INSTDIR\${EXENAME}"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DetailPrint "$(DataKept)"
SectionEnd
