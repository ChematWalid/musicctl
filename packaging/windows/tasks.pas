{ The tasks of the timers do not start while the files are replaced. A task of its own turns them on again, and puts the
  version before back, if this setup cannot: it was ended, or the computer went off. It does nothing while a setup runs,
  which has the mutex, and has the mutex itself while it works. It comes again until all is done. Its script is the file
  SafetyFile, as the command line of a task is a fragile place for it, and SafetyLog has what came of it. }
const
  SafetyTask = 'musicctl-after-setup';
  MinutesUntilSafety = '10';
  SafetyFile = 'after-setup.ps1';
  SafetyLog = '{localappdata}\musicctl\after-setup.log';
  Notes =
    'function Note($Text) { [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName(''%1'')); ' +
    '[IO.File]::AppendAllText(''%1'', (Get-Date -Format s) + '' '' + $Text + [Environment]::NewLine) }; ' +
    'function Leave($Why) { Note ($Why + '' '' + ($Error -join '' '')); exit 1 }; ';
  RunFile =
    '& ([scriptblock]::Create([IO.File]::ReadAllText(''%1'')))';
  UnlessASetupRuns =
    '$isFirst = $false; $mutex = [Threading.Mutex]::new($false, ''%1'', [ref]$isFirst); ' +
    'if (-not $isFirst) { Note ''A setup runs, so nothing was done.''; exit 0 }; ';
  TurnOnTasks =
    '$held = Get-ScheduledTask ''%1'' -ErrorAction SilentlyContinue; if ($held) { ' +
    '$names = $held.Description.Split([char]124); ' +
    '$names | ForEach-Object { Enable-ScheduledTask $_ -ErrorAction SilentlyContinue }; ' +
    '$off = @($names | Where-Object { (Get-ScheduledTask $_ -ErrorAction SilentlyContinue).State -eq ''Disabled'' }); ' +
    'if ($off) { Leave (''Still off: '' + ($off -join '', '') + ''.'') }; Note ''The tasks are on again.''; ' +
    'Unregister-ScheduledTask ''%1'' -Confirm:$false; ' +
    'Remove-Item -LiteralPath ''%2'' -ErrorAction SilentlyContinue } else { exit 0 }';
  TurnOffTasks =
    '$ErrorActionPreference = ''Stop''; ' +
    '$own = @(Get-ScheduledTask -TaskPath ''\'' | Where-Object { $_.State -ne ''Disabled'' -and ' +
    '($_.Actions | Where-Object { $_.CimClass.CimClassName -eq ''MSFT_TaskExecAction'' -and ' +
    '($_.Execute + $_.Arguments).IndexOf(''%1\'', [StringComparison]::OrdinalIgnoreCase) -ge 0 }) }); ' +
    '$action = New-ScheduledTaskAction conhost.exe (''--headless powershell.exe -NoProfile -Command '' + ' +
    '[char]34 + ''%2'' + [char]34); ' +
    '$when = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(%4) ' +
    '-RepetitionInterval (New-TimeSpan -Minutes %4); ' +
    '$how = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries ' +
    '-MultipleInstances Queue; ' +
    '[void](Register-ScheduledTask ''%3'' -Action $action -Trigger $when -Settings $how ' +
    '-Description ((@(''none'') + @($own | ForEach-Object TaskName)) -join [char]124)); ' +
    '$own | Disable-ScheduledTask';

var
  TasksAreOff: Boolean;

function Quoted(Text: String): String;
var
  EndsAWordOfPowerShell, Quote: String;
  I: Integer;
begin
  Result := Text;
  EndsAWordOfPowerShell := #39 + #8216 + #8217 + #8218 + #8219;
  for I := 1 to Length(EndsAWordOfPowerShell) do begin
    Quote := Copy(EndsAWordOfPowerShell, I, 1);
    StringChangeEx(Result, Quote, Quote + Quote, True);
  end;
end;

procedure RunPowerShell(Script: String);
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -Command "' + Script + '"', '',
    SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Log('PowerShell ended with ' + IntToStr(Code) + ': ' + Script);
end;

function NotesScript: String;
begin
  Result := FmtMessage(Notes, [Quoted(ExpandConstant(SafetyLog))]);
end;

function TurnOnScript: String;
begin
  Result := FmtMessage(PutBackOldVersion, [Quoted(ExpandConstant('{app}')), OldVersion, IsReplaced]) +
    FmtMessage(TurnOnTasks, [SafetyTask, Quoted(InApp(SafetyFile))]);
end;

procedure WriteSafetyFile;
var
  Lines: TArrayOfString;
begin
  SetArrayLength(Lines, 1);
  Lines[0] := NotesScript + FmtMessage(UnlessASetupRuns, ['{#Mutex}']) + TurnOnScript;
  if not SaveStringsToUTF8File(InApp(SafetyFile), Lines, False) then
    Log('Not written: ' + InApp(SafetyFile));
end;

procedure HoldTasks;
begin
  TasksAreOff := True;
  RunPowerShell(NotesScript + TurnOnScript);
  WriteSafetyFile;
  RunPowerShell(FmtMessage(TurnOffTasks, [Quoted(ExpandConstant('{app}')),
    Quoted(FmtMessage(RunFile, [Quoted(InApp(SafetyFile))])), SafetyTask, MinutesUntilSafety]));
end;

procedure ReleaseTasks;
begin
  if TasksAreOff then
    RunPowerShell(NotesScript + TurnOnScript);
  TasksAreOff := False;
end;

procedure KeepNewVersion;
begin
  ForgetOldVersion;
  ReleaseTasks;
end;

procedure DeinitializeSetup;
begin
  ReleaseTasks;
end;
