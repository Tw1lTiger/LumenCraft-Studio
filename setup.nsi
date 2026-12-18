Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!define APP "LumenCraft Studio"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\LumenCraftStudio"
Name "${APP} 1.0 RC5"
OutFile "dist\LumenCraft-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\LumenCraft Studio"
SetCompressor /SOLID lzma
!define MUI_ICON "LumenCraft.ico"
!define MUI_UNICON "LumenCraft.ico"
VIProductVersion "1.0.0.5"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} Setup"
VIAddVersionKey "FileVersion" "1.0 RC5"
VIAddVersionKey "LegalCopyright" "Copyright 2026 Tw1lTiger"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "LICENSE"
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\LumenCraft.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Требуется Windows x64." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File "dist\LumenCraft.exe"
  File "LICENSE"
  File "THIRD_PARTY.md"
  SetOutPath "$INSTDIR\licenses"
  File /r "dist\licenses\*"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\LumenCraft Studio.lnk" "$INSTDIR\LumenCraft.exe"
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "1.0 RC5"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "Tw1lTiger"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\LumenCraft.exe"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${REGKEY}" "URLInfoAbout" "https://github.com/Tw1lTiger/LumenCraft-Studio"
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$INSTDIR\LumenCraft.exe"
  IfFileExists "$INSTDIR\LumenCraft.exe" 0 +3
    MessageBox MB_ICONSTOP "Закройте LumenCraft Studio и повторите удаление." /SD IDOK
    Abort
  Delete "$SMPROGRAMS\LumenCraft Studio.lnk"
  DeleteRegKey HKCU "${REGKEY}"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\THIRD_PARTY.md"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
