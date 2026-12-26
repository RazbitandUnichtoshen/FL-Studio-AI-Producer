#define MyAppName "FL Studio AI Producer"
#define MyAppVersion "0.1.0"
[Setup]
AppId={{A0F2A6F0-5C39-4F1D-A0B7-2A2F6B9E12D1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={tmp}\FLStudioAIProducerSetup
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=FLStudioAIProducer-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=no
; The installer launches uv, which creates Python junctions in the user's profile.
; RedirectionGuard blocks those unprivileged junctions (Windows error 448).
; This installer is per-user, writes only to user-writable locations, and does not elevate.
RedirectionGuard=no
[Files]
Source: "..\install-windows.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\bridge\agent.py"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\bridge\windows_control.py"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\bridge\config.example.json"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\bridge\device_FLMCP.py"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\bridge\Install-FLController.ps1"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\desktop\KitanAIStudio.ps1"; DestDir: "{app}\desktop"; Flags: ignoreversion
[Run]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoExit -NoProfile -ExecutionPolicy Bypass -File ""{app}\install-windows.ps1"""; Flags: waituntilterminated
