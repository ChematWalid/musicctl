; The installer for Windows, for one user and without administrator rights. See build.ps1.
#ifndef Version
  #error Give the version: iscc /DVersion=1.2.3
#endif

[Setup]
AppId={{02BF0DEA-22D2-46E1-A098-4E45B859AF69}
AppName=musicctl
AppVersion={#Version}
AppPublisher=musicctl
AppPublisherURL=https://github.com/ChematWalid/musicctl
PrivilegesRequired=lowest
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\musicctl
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\musicctl-gui.exe
ChangesEnvironment=yes
; An open window, its server and a counting task are ended; the task is started again by Windows.
CloseApplications=force
RestartApplications=no
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=musicctl-{#Version}-windows-setup
SolidCompression=yes
WizardStyle=modern

[InstallDelete]
; What an older version had, and this one has not.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "build\windows\musicctl\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\musicctl"; Filename: "{app}\musicctl-gui.exe"

[Run]
Filename: "{app}\musicctl-gui.exe"; Description: "Open musicctl"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\musicctl.exe"; Parameters: "-q timer disable watch"; Flags: runhidden; RunOnceId: "watch"
Filename: "{app}\musicctl.exe"; Parameters: "-q timer disable daily"; Flags: runhidden; RunOnceId: "daily"
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Get-Process musicctl, musicctl-gui -ErrorAction SilentlyContinue | Where-Object Path -like '{app}\*' | Stop-Process -Force; Start-Sleep 1"""; Flags: runhidden; RunOnceId: "running"

[Code]
const
  Environment = 'Environment';

function PathWithout(Folder: String): String;
var
  Rest, Item: String;
  Place: Integer;
begin
  Result := '';
  if not RegQueryStringValue(HKCU, Environment, 'Path', Rest) then
    exit;
  while Rest <> '' do begin
    Place := Pos(';', Rest);
    if Place = 0 then
      Place := Length(Rest) + 1;
    Item := Copy(Rest, 1, Place - 1);
    Delete(Rest, 1, Place);
    if (Item <> '') and (CompareText(RemoveBackslash(Item), Folder) <> 0) then
      Result := Result + Item + ';';
  end;
end;

procedure CurStepChanged(Step: TSetupStep);
var
  Folder: String;
begin
  Folder := ExpandConstant('{app}');
  if Step = ssPostInstall then
    RegWriteExpandStringValue(HKCU, Environment, 'Path', PathWithout(Folder) + Folder);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    RegWriteExpandStringValue(HKCU, Environment, 'Path', PathWithout(ExpandConstant('{app}')));
  if Step = usPostUninstall then
    SuppressibleMsgBox('Your music and your playlists are where they were.' + #13#10#13#10 +
      'Your settings are still in ' + ExpandConstant('{userappdata}\musicctl') + ', and what musicctl remembers in ' +
      ExpandConstant('{localappdata}\musicctl') + '. Delete these two folders if you do not want them any more.',
      mbInformation, MB_OK, IDOK);
end;
