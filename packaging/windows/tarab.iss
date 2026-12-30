#ifndef Version
  #error Give the version: iscc /DVersion=1.2.3
#endif
#define Id "02BF0DEA-22D2-46E1-A098-4E45B859AF69"
#define Mutex "musicctl-setup"

[Setup]
AppId={{{#Id}}
AppName=Tarab
AppVersion={#Version}
AppPublisher=Tarab
AppPublisherURL=https://github.com/ChematWalid/musicctl
PrivilegesRequired=lowest
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Tarab
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\tarab-gui.exe
SetupIconFile=gui\assets\tarab.ico
ChangesEnvironment=yes
SetupMutex={#Mutex}
CloseApplications=force
RestartApplications=no
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=tarab-{#Version}-windows-setup
SolidCompression=yes
WizardStyle=modern

#ifdef LargeText
[LangOptions]
DialogFontSize=13

#endif
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\is-*.tmp"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\is-*.tmp"
Type: filesandordirs; Name: "{app}\old-version"
Type: files; Name: "{app}\old-version-is-replaced"
Type: files; Name: "{app}\after-setup.ps1"
Type: files; Name: "{app}\after-setup.log"

[Files]
Source: "build\windows\tarab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Tarab"; Filename: "{app}\tarab-gui.exe"

[Run]
Filename: "{app}\tarab-gui.exe"; Description: "Open Tarab"; Flags: nowait postinstall skipifsilent
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Get-ScheduledTask tarab-*, musicctl-* | Where-Object {{ $_.State -ne 'Disabled' -and $_.Triggers.Repetition.Interval } | Start-ScheduledTask"""; Flags: runhidden; Check: ReplacesAVersion; BeforeInstall: KeepNewVersion
Filename: "{app}\tarab-gui.exe"; Flags: nowait skipifnotsilent; Check: GuiWasOpen
Filename: "{app}\musicctl-gui.exe"; Flags: nowait skipifnotsilent; Check: FormerGuiWasOpen

[UninstallRun]
Filename: "{app}\tarab.exe"; Parameters: "-q timer disable all"; Flags: runhidden; RunOnceId: "timers"
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Get-Process tarab, tarab-gui, musicctl, musicctl-gui -ErrorAction SilentlyContinue | Where-Object Path -like '{app}\*' | Stop-Process -Force; Start-Sleep 1"""; Flags: runhidden; RunOnceId: "running"

[Code]
const
  Environment = 'Environment';
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#Id}}_is1';
  UntickedValue = 'musicctl: programs that were unticked';
  SecondsForUnfinishedWork = '40';
  EndAndSayWhichGui =
    '$own = { Get-Process tarab, tarab-gui, musicctl, musicctl-gui -ErrorAction SilentlyContinue | Where-Object Path -like ''%1\*'' }; ' +
    '$guis = @(& $own | Where-Object Name -like ''*-gui''); $guis | Stop-Process -Force; ' +
    'Get-CimInstance Win32_Process -Filter ''Name = ''''tarab.exe'''' or Name = ''''musicctl.exe'''''' | ' +
    'Where-Object CommandLine -like ''*--with-stdin*'' | ' +
    'ForEach-Object { Wait-Process $_.ProcessId -Timeout %2 -ErrorAction SilentlyContinue }; ' +
    '& $own | Stop-Process -Force; Start-Sleep 1; ' +
    'exit $(if ($guis.Name -contains ''musicctl-gui'') { %4 } elseif ($guis) { %3 } else { 0 })';
  GuiRan = 1;
  FormerGuiRan = 2;

var
  VersionBefore: String;
  GuiBefore: Integer;
  Unticked: String;

function ReplacesAVersion: Boolean;
begin
  Result := VersionBefore <> '';
end;

function GuiWasOpen: Boolean;
begin
  Result := GuiBefore = GuiRan;
end;

{ An update by 0.4.2 looks for the GUI of this name afterwards, and opens it if there is none. }
function FormerGuiWasOpen: Boolean;
begin
  Result := GuiBefore = FormerGuiRan;
end;

function IsOlderThanBefore: Boolean;
var
  This, Before: Int64;
begin
  Result := StrToVersion('{#Version}', This) and StrToVersion(VersionBefore, Before) and
    (ComparePackedVersion(This, Before) < 0);
end;

function InitializeSetup: Boolean;
begin
  RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion', VersionBefore);
  RegQueryStringValue(HKCU, UninstallKey, UntickedValue, Unticked);
  Result := not IsOlderThanBefore or (SuppressibleMsgBox('Tarab ' + VersionBefore +
    ' is installed, and this one is older: {#Version}. Go back to it?' + #13#10#13#10 +
    'It may not understand everything that the newer one saved, so a backup of your playlists and settings is put ' +
    'into your documents first.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES);
end;

#include "old-version.pas"
#include "tasks.pas"

procedure EndWhatRuns;
begin
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -Command "' + FmtMessage(EndAndSayWhichGui, [Quoted(ExpandConstant('{app}')), SecondsForUnfinishedWork,
    IntToStr(GuiRan), IntToStr(FormerGuiRan)]) + '"',
    '', SW_HIDE, ewWaitUntilTerminated, GuiBefore) then
    GuiBefore := 0;
end;

function BackupProblem: String;
var
  Backup: String;
  Code: Integer;
begin
  Result := '';
  Backup := ExpandConstant('{userdocs}\tarab-backup-') + VersionBefore +
    GetDateTimeString('-yyyymmdd-hhnnss', '-', ':') + '.zip';
  Exec(ExpandConstant('{app}\tarab.exe'), '-q backup -o "' + Backup + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if not FileExists(Backup) then
    Result := 'The backup could not be written, so nothing was changed: ' + Backup + #13#10#13#10 +
      '"tarab backup" in a terminal says why. To go back without a backup, uninstall Tarab first: your ' +
      'music and your settings stay.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not ReplacesAVersion then
    exit;
  if IsOlderThanBefore then
    Result := BackupProblem;
  if Result = '' then begin
    HoldTasks;
    EndWhatRuns;
    if not OldVersionIsKept then
      Result := 'Files of Tarab are in use, so nothing was changed. Close what uses them, such as a terminal in ' +
        ExpandConstant('{app}') + ', or restart the computer. Then try again.';
  end;
end;

#include "programs.pas"

procedure SayWhatIsReplaced;
begin
  WizardForm.PageDescriptionLabel.Caption := 'Your music, playlists, settings and logins stay as they are.';
  WizardForm.ReadyLabel.Caption := 'Tarab closes for a moment. Music that plays goes on.';
  if IsOlderThanBefore then
    WizardForm.PageNameLabel.Caption := 'Go back from Tarab ' + VersionBefore + ' to {#Version}'
  else if VersionBefore = '{#Version}' then begin
    WizardForm.PageNameLabel.Caption := 'Repair Tarab {#Version}';
    WizardForm.NextButton.Caption := '&Repair';
  end else begin
    WizardForm.PageNameLabel.Caption := 'Update Tarab ' + VersionBefore + ' to {#Version}';
    WizardForm.NextButton.Caption := '&Update';
  end;
end;

procedure CurPageChanged(Page: Integer);
begin
  if ReplacesAVersion and (Page = wpReady) then
    SayWhatIsReplaced;
  if Page = ProgramsPage.ID then begin
    WizardForm.CancelButton.Visible := False;
    NameNextButton(nil);
  end;
  if Page = wpFinished then begin
    WizardForm.FinishedHeadingLabel.Caption := 'Tarab {#Version} is installed';
    if OffersAreRead and (GetArrayLength(Offers) = 0) then
      WizardForm.FinishedLabel.Caption := 'It is not known which programs are missing. Tarab offers mpv, yt-dlp ' +
        'and others when it needs them.' + #13#10#13#10 + SetupMessage(msgClickFinish);
  end;
end;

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
  if Step = ssPostInstall then begin
    RegWriteExpandStringValue(HKCU, Environment, 'Path', PathWithout(Folder) + Folder);
    SaveUnticked;
    if WizardSilent and (ExpandConstant('{param:PROGRAMS}') <> '') then
      InstallNamed(ExpandConstant('{param:PROGRAMS}'));
  end;
end;

{ As in tarab/platform/former.py: whoever had musicctl still has its folders. }
function FolderIn(Parent: String): String;
begin
  Result := ExpandConstant(Parent + '\tarab');
  if not DirExists(Result) and DirExists(ExpandConstant(Parent + '\musicctl')) then
    Result := ExpandConstant(Parent + '\musicctl');
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    RegWriteExpandStringValue(HKCU, Environment, 'Path', PathWithout(ExpandConstant('{app}')));
  if Step = usPostUninstall then
    SuppressibleMsgBox('Your music and your playlists are where they were.' + #13#10#13#10 +
      'Your settings are still in ' + FolderIn('{userappdata}') + ', and what Tarab remembers in ' +
      FolderIn('{localappdata}') + '. Delete these two folders if you do not want them any more.',
      mbInformation, MB_OK, IDOK);
end;
