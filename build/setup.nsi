Unicode true
!include "MUI2.nsh"
Name "Studio IA"
OutFile "..\Studio-Setup.exe"
InstallDir "$LOCALAPPDATA\StudioIA"
RequestExecutionLevel user
SetCompressor /SOLID zlib
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\app\Studio.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"
Section
SetOutPath "$INSTDIR\app"
File "..\app\*.py"
File "..\app\*.js"
File "..\app\*.html"
File "..\app\*.json"
File "..\app\*.sql"
File "..\app\Studio.exe"
File /r /x __pycache__ "..\app\runtime"
CreateDirectory "$INSTDIR\models"
CreateDirectory "$INSTDIR\data"
CreateShortcut "$SMPROGRAMS\Studio IA.lnk" "$INSTDIR\app\Studio.exe"
CreateShortcut "$DESKTOP\Studio IA.lnk" "$INSTDIR\app\Studio.exe"
WriteUninstaller "$INSTDIR\Uninstall.exe"
WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\StudioIA" "DisplayName" "Studio IA"
WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\StudioIA" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd
Section "Uninstall"
DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "StudioIA"
DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\StudioIA"
Delete "$SMPROGRAMS\Studio IA.lnk"
Delete "$DESKTOP\Studio IA.lnk"
RMDir /r "$INSTDIR\app\runtime"
RMDir /r "$INSTDIR\app\engines"
Delete "$INSTDIR\app\Studio.exe"
Delete "$INSTDIR\app\*.py"
Delete "$INSTDIR\app\*.sql"
Delete "$INSTDIR\app\*.js"
Delete "$INSTDIR\app\admin.html"
Delete "$INSTDIR\app\catalog.json"
Delete "$INSTDIR\Uninstall.exe"
SectionEnd
