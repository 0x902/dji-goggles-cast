; Inno Setup script for the GoggleCast installer. packaging/build_windows.py passes the version,
; name, file stem, and publisher from goggle_cast/app/brand.py
#ifndef Name
  #define Name "GoggleCast"
#endif
#ifndef Stem
  #define Stem "GoggleCast"
#endif
#ifndef Publisher
  #define Publisher "Yasir"
#endif
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{435B0B36-3418-4A59-902A-631F281ACD18}
AppName={#Name}
AppVerName={#Name} {#Version} for DJI Goggles
AppVersion={#Version}
AppPublisher={#Publisher}
; installs for the current user, so no administrator prompt
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#Name}
DefaultGroupName={#Name}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename={#Stem}-{#Version}-Setup
SetupIconFile=goggle-cast.ico
UninstallDisplayIcon={app}\{#Name}.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\{#Name}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Open {#Name}"; Flags: nowait postinstall skipifsilent
