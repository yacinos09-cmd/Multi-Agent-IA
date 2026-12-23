Unicode true
Name "Studio IA"
OutFile "../app/Studio.exe"
RequestExecutionLevel user
SilentInstall silent
Section
SetOutPath "$EXEDIR"
Exec '"$EXEDIR\runtime\pythonw.exe" "$EXEDIR\main.py"'
IfErrors 0 +2
MessageBox MB_ICONSTOP "Impossible de lancer Studio IA."
SectionEnd
