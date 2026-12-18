#define MiraStandardName "MIRA Preview"
#define MiraCreatorName "MIRA Preview with Creator"
#ifdef MiraWithCreator
  #define MiraPreviewName MiraCreatorName
  #define MiraOtherName MiraStandardName
#else
  #define MiraPreviewName MiraStandardName
  #define MiraOtherName MiraCreatorName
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
#ifdef MiraWithCreator
Source: "..\..\experiments\assembly\upstream\GridSearch-LICENSE.txt"; DestDir: "{app}\licenses\assembly"; Flags: ignoreversion
Source: "..\..\experiments\assembly\upstream\GridSearch.md"; DestDir: "{app}\licenses\assembly"; Flags: ignoreversion
#endif

[Icons]
Name: "{group}\{#MiraPreviewName}"; Filename: "{app}\FrontierHub.exe"
Name: "{userdesktop}\{#MiraPreviewName}"; Filename: "{app}\FrontierHub.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FrontierHub.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#MiraPreviewName}}"; Flags: postinstall skipifsilent unchecked nowait runasoriginaluser

[CustomMessages]
english.MiraEditionOwnsFolder=Another edition of MIRA is already installed in this folder. Choose a different folder for this edition.
zhcn.MiraEditionOwnsFolder=此文件夹已安装另一个版本的 MIRA。请为当前版本选择其他文件夹。

[Code]
function EditionOwnsSelectedFolder(): Boolean;
var
  OtherDir: String;
begin
  Result := False;
  { Read only the other per-user Inno AppId; never scan or modify registrations. }
  if not RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#MiraOtherName}_is1',
    'InstallLocation', OtherDir) then
    Exit;
  if (OtherDir = '') or (not PathIsRooted(OtherDir)) then
    Exit;
  Result := PathSame(
    RemoveBackslashUnlessRoot(ExpandFileName(OtherDir)),
    RemoveBackslashUnlessRoot(ExpandFileName(WizardDirValue)));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (not WizardSilent) and EditionOwnsSelectedFolder() then
  begin
    MsgBox(ExpandConstant('{cm:MiraEditionOwnsFolder}'), mbError, MB_OK);
    Result := False;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  { Covers unattended arguments and the interval after the directory page. }
  if EditionOwnsSelectedFolder() then
    Result := ExpandConstant('{cm:MiraEditionOwnsFolder}');
end;
