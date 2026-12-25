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
[Files]
Source: "..\install-windows.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\bridge\agent.py"; DestDir: "{app}\bridge"; Flags: ignoreversion
Source: "..\bridge\config.example.json"; DestDir: "{app}\bridge"; Flags: ignoreversion
[Run]
Filename: "powershell.exe"; Parameters: "-NoExit -NoProfile -ExecutionPolicy Bypass -File ""{app}\install-windows.ps1"""; Flags: waituntilterminated
