[Setup]
AppName=Frontier Hub Preview
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Frontier Hub Preview
DefaultGroupName=Frontier Hub Preview
OutputDir=output
OutputBaseFilename=FrontierHub-Preview-Windows-x64
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\FrontierHub.exe

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\..\dist\FrontierHub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Frontier Hub Preview"; Filename: "{app}\FrontierHub.exe"
