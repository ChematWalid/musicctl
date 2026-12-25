{ The tasks of the timers do not start while the files are replaced. A task of its own turns them on again, and puts the
  version before back, if this setup cannot: it was ended, or the computer went off. It does nothing while a setup runs,
  which has the mutex, and has the mutex itself while it works. It comes again until all is done. }
const
  SafetyTask = 'musicctl-after-setup';
  MinutesUntilSafety = '10';
  UnlessASetupRuns =
    '$isFirst = $false; $mutex = [Threading.Mutex]::new($false, ''%1'', [ref]$isFirst); if (-not $isFirst) { exit 0 }; ';
  TurnOnTasks =
    '$held = Get-ScheduledTask ''%1'' -ErrorAction SilentlyContinue; if ($held) { ' +
    '$names = $held.Description.Split([char]124); ' +
    '$names | ForEach-Object { Enable-ScheduledTask $_ -ErrorAction SilentlyContinue }; ' +
    'if ($names | Where-Object { (Get-ScheduledTask $_ -ErrorAction SilentlyContinue).State -eq ''Disabled'' }) ' +
    '{ exit 1 }; ' +
    'Unregister-ScheduledTask ''%1'' -Confirm:$false } else { exit 0 }';
  TurnOffTasks =
    '$ErrorActionPreference = ''Stop''; ' +
    '$own = @(Get-ScheduledTask -TaskPath ''\'' | Where-Object { $_.State -ne ''Disabled'' -and ' +
    '($_.Actions | Where-Object { $_.CimClass.CimClassName -eq ''MSFT_TaskExecAction'' -and ' +
    '($_.Execute + $_.Arguments).IndexOf(''%1\'', [StringComparison]::OrdinalIgnoreCase) -ge 0 }) }); ' +
    '$action = New-ScheduledTaskAction conhost.exe (''--headless powershell.exe -NoProfile -Command '' + ' +
    '[char]34 + ''%2'' + [char]34); ' +
    '$when = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(%4) ' +
    '-RepetitionInterval (New-TimeSpan -Minutes %4); ' +
    '$how = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; ' +
    '[void](Register-ScheduledTask ''%3'' -Action $action -Trigger $when -Settings $how ' +
    '-Description ((@(''none'') + @($own | ForEach-Object TaskName)) -join [char]124)); ' +
    '$own | Disable-ScheduledTask';

var
  TasksAreOff: Boolean;

function Quoted(Text: String): String;
var
  EndsAWordOfPowerShell: String;
  I: Integer;
begin
  Result := Text;
  EndsAWordOfPowerShell := #39 + #8216 + #8217 + #8218 + #8219;
  for I := 1 to Length(EndsAWordOfPowerShell) do
    StringChangeEx(Result, Copy(EndsAWordOfPowerShell, I, 1), Copy(EndsAWordOfPowerShell, I, 1) + Copy(EndsAWordOfPowerShell, I, 1), True);
end;

procedure RunPowerShell(Script: String);
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -Command "' + Script + '"', '',
    SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Log('PowerShell ended with ' + IntToStr(Code) + ': ' + Script);
end;

function TurnOnScript: String;
begin
  Result := FmtMessage(PutBackOldVersion, [Quoted(ExpandConstant('{app}')), OldVersion, IsReplaced]) +
    FmtMessage(TurnOnTasks, [SafetyTask]);
end;

procedure HoldTasks;
begin
  TasksAreOff := True;
  RunPowerShell(TurnOnScript);
  RunPowerShell(FmtMessage(TurnOffTasks, [Quoted(ExpandConstant('{app}')),
    Quoted(FmtMessage(UnlessASetupRuns, ['{#Mutex}']) + TurnOnScript), SafetyTask, MinutesUntilSafety]));
end;

procedure ReleaseTasks;
begin
  if TasksAreOff then
    RunPowerShell(TurnOnScript);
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
