!include "MUI2.nsh"

; Custom styling to match NoDAW Orchestrator Chromatic Nihilism / cyber-HUD aesthetic
; Dark void background, cyan/magenta accents, precise typography

!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"

!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_BITMAP "header.bmp"
!define MUI_HEADERIMAGE_RIGHT

!define MUI_WELCOMEFINISHPAGE_BITMAP "sidebar.bmp"

!define MUI_BGCOLOR "040406"
!define MUI_TEXTCOLOR "E8E8F0"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Name "NoDAW Orchestrator"
OutFile "NoDAW Orchestrator Setup.exe"
InstallDir "$LOCALAPPDATA\NoDAW Orchestrator"

Section "Install"
  SetOutPath $INSTDIR
  File /r "dist\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\NoDAW Orchestrator.lnk" "$INSTDIR\NoDAW Orchestrator.exe"
  CreateShortcut "$SMPROGRAMS\NoDAW Orchestrator.lnk" "$INSTDIR\NoDAW Orchestrator.exe"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR"
  Delete "$DESKTOP\NoDAW Orchestrator.lnk"
  Delete "$SMPROGRAMS\NoDAW Orchestrator.lnk"
SectionEnd
