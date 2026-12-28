#ifndef Payload
  #error Run scripts\publish.ps1 -Installer to supply a clean publish directory.
#endif

[Setup]
AppId={{3CDE737D-5114-4FA9-A31F-705A92D2E4E1}
AppName=Vietsub Studio
AppVersion=Development
AppPublisherURL=https://github.com/tbao4151/translate_film
DefaultDirName={localappdata}\Programs\Vietsub Studio
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
UninstallDisplayIcon={app}\VietsubStudio.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputBaseFilename=VietsubStudio-Setup-win-x64
CloseApplications=no
RestartApplications=no

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{userprograms}\Vietsub Studio"; Filename: "{app}\VietsubStudio.exe"; WorkingDir: "{app}"
