[Setup]
AppName=MIRA Preview
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\MIRA Preview
DefaultGroupName=MIRA Preview
OutputDir=output
OutputBaseFilename=FrontierHub-Preview-Windows-x64
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\FrontierHub.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\..\dist\FrontierHub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MIRA Preview"; Filename: "{app}\FrontierHub.exe"
