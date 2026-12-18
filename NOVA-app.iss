#define MyAppName "NOVA-app"
#define MyAppVersion "0.1.16"
#define MyAppPublisher "NOVA"
#define MyAppExeName "NOVA-app.exe"

[Setup]
AppId={{8E99BD36-02B7-4F58-BE0A-1BDFFAA11001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\NOVA-app
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
CloseApplications=yes
CloseApplicationsFilter=NOVA-app.exe
OutputDir=installer-output
OutputBaseFilename=NOVA-app-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "dist\NOVA-app.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "templates\*.csv"; DestDir: "{app}\templates"; Flags: ignoreversion
Source: "templates\README.md"; DestDir: "{app}\templates"; Flags: ignoreversion
Source: "docs\*.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\NOVA-app"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\NOVA-app"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Iniciar NOVA-app"; Flags: postinstall nowait skipifsilent
