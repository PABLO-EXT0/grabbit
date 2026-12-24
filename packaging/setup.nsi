; Grabbit-Setup.exe: the one file to download on Windows. No administrator needed.
;   makensis -DVERSION=1.2.3 -DPAYLOAD=<folder> -DOUTPUT=<file> packaging/setup.nsi
; PAYLOAD is what Grabbit-windows-x64.zip holds. Its install script, which updates use as well,
; does the installing; this carries it, lists Grabbit under "Installed apps" and can uninstall.
; /S installs or uninstalls without a window; the exit code is then not 0 if it did not work.
Unicode true
!include MUI2.nsh
!include LogicLib.nsh

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Grabbit"
!define EXTENSION_HELP "https://github.com/PABLO-EXT0/grabbit#extension"

Name "Grabbit"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Grabbit"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "Grabbit ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "Grabbit"
VIAddVersionKey ProductVersion "${VERSION}"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey FileDescription "Grabbit Setup"
VIAddVersionKey LegalCopyright "GPL-3.0"

!define MUI_ICON "grabbit.ico"
!define MUI_UNICON "grabbit.ico"
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "Grabbit is installed"
!define MUI_FINISHPAGE_TEXT "When it first starts, Grabbit downloads the video tools it needs by itself.$\r$\n$\r$\nTo get a Download button on videos, add Grabbit to your browser as well."
!define MUI_FINISHPAGE_RUN "$INSTDIR\app\Grabbit.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Start Grabbit"
!define MUI_FINISHPAGE_LINK "How to add Grabbit to your browser"
!define MUI_FINISHPAGE_LINK_LOCATION "${EXTENSION_HELP}"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Windows refuses to write to a running program. A browser's grabbit-host is no reason to stop:
; it only passes messages on, and the browser starts it again.
!macro WaitUntilClosed un
Function ${un}WaitUntilClosed
  nsExec::Exec 'taskkill /F /IM grabbit-host.exe'
  Pop $0
  ${DoWhile} ${FileExists} "$INSTDIR\app\Grabbit.exe"
    ClearErrors
    FileOpen $0 "$INSTDIR\app\Grabbit.exe" a
    ${IfNot} ${Errors}
      FileClose $0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Grabbit is running. Quit it first: right-click its icon near the clock and choose Quit. Then press Retry." /SD IDCANCEL IDRETRY +3
    SetErrorLevel 3
    Abort "Grabbit is running."
  ${Loop}
FunctionEnd
!macroend
!insertmacro WaitUntilClosed ""
!insertmacro WaitUntilClosed "un."

Section
  Call WaitUntilClosed
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\grabbit"
  DetailPrint "Unpacking..."
  SetDetailsPrint none
  File /r "${PAYLOAD}\*"
  SetDetailsPrint both

  ; This is a 32-bit program: Sysnative is where it finds the 64-bit PowerShell.
  StrCpy $1 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${IfNot} ${FileExists} $1
    StrCpy $1 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
  nsExec::ExecToLog '"$1" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\grabbit\install_windows.ps1"'
  Pop $0
  SetOutPath "$TEMP" ; or the unpacked folder could not be deleted
  ${If} $0 != 0
    MessageBox MB_OK|MB_ICONSTOP "Grabbit could not be installed. Press Show details to see why, then run this setup again." /SD IDOK
    SetErrorLevel 1
    Abort "Grabbit was not installed."
  ${EndIf}

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Grabbit"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\app\Grabbit.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "PABLO-EXT0"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

; A program that was just stopped, or a virus scanner, may hold a file for a moment.
!macro RemoveFolder PATH
  ${For} $1 1 20
    RMDir /r "${PATH}"
    ${IfNot} ${FileExists} "${PATH}\*.*"
      ${ExitFor}
    ${EndIf}
    Sleep 500
  ${Next}
!macroend

Section Uninstall
  Call un.WaitUntilClosed
  SetOutPath "$TEMP"
  !insertmacro RemoveFolder "$INSTDIR\app"
  !insertmacro RemoveFolder "$INSTDIR\chrome-extension"
  !insertmacro RemoveFolder "$INSTDIR\extension"
  !insertmacro RemoveFolder "$INSTDIR\native"
  !insertmacro RemoveFolder "$INSTDIR\tools"
  !insertmacro RemoveFolder "$INSTDIR\cache" ; Qt makes it
  Delete "$SMPROGRAMS\Grabbit.lnk"
  DeleteRegKey HKCU "Software\Mozilla\NativeMessagingHosts\com.grabbit.host"
  DeleteRegKey HKCU "Software\Google\Chrome\NativeMessagingHosts\com.grabbit.host"
  DeleteRegKey HKCU "Software\Chromium\NativeMessagingHosts\com.grabbit.host"
  DeleteRegKey HKCU "Software\Microsoft\Edge\NativeMessagingHosts\com.grabbit.host"
  DeleteRegKey HKCU "Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\com.grabbit.host"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete Grabbit's settings and its list of downloads? The files you downloaded stay either way." /SD IDNO IDNO keep
  RMDir /r "$INSTDIR\data"
keep:
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR" ; only if nothing is left in it
SectionEnd
