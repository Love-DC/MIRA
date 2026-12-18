#ifdef MiraWithCreator
  #define MiraPreviewName "MIRA Preview with Creator"
#else
  #define MiraPreviewName "MIRA Preview"
#endif

[Setup]
AppId={#MiraPreviewName}
AppName={#MiraPreviewName}
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\{#MiraPreviewName}
DefaultGroupName={#MiraPreviewName}
OutputDir=output
OutputBaseFilename=FrontierHub-Preview-Windows-x64
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\FrontierHub.exe
LanguageDetectionMethod=uilanguage
ShowLanguageDialog=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "zhcn"; MessagesFile: "i18n\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\..\dist\FrontierHub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MiraPreviewName}"; Filename: "{app}\FrontierHub.exe"
Name: "{userdesktop}\{#MiraPreviewName}"; Filename: "{app}\FrontierHub.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FrontierHub.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#MiraPreviewName}}"; Flags: postinstall skipifsilent unchecked nowait runasoriginaluser
