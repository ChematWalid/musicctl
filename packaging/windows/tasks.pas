{ The tasks of the timers do not start while the files are replaced. A task of its own turns them on again, and puts the
  version before back, if this setup cannot: it was ended, or the computer went off. }
const
  SafetyTask = 'musicctl-after-setup';
  MinutesUntilSafety = '10';
  TurnOnTasks =
    '$held = Get-ScheduledTask ''%1'' -ErrorAction SilentlyContinue; if ($held) { ' +
    '$held.Description.Split([char]124) | ForEach-Object { Enable-ScheduledTask $_ -ErrorAction SilentlyContinue }; ' +
    'Unregister-ScheduledTask ''%1'' -Confirm:$false } else { exit 0 }';
  TurnOffTasks =
    '$ErrorActionPreference = ''Stop''; ' +
    '$own = @(Get-ScheduledTask -TaskPath ''\'' | Where-Object { $_.State -ne ''Disabled'' -and ' +
    '($_.Actions | Where-Object { $_.CimClass.CimClassName -eq ''MSFT_TaskExecAction'' -and ' +
    '($_.Execute + $_.Arguments).IndexOf(''%1\'', [StringComparison]::OrdinalIgnoreCase) -ge 0 }) }); ' +
    '$action = New-ScheduledTaskAction conhost.exe (''--headless powershell.exe -NoProfile -Command '' + ' +
    '[char]34 + ''%2'' + [char]34); ' +
    '$when = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(%4); ' +
    '$how = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; ' +
    '[void](Register-ScheduledTask ''%3'' -Action $action -Trigger $when -Settings $how ' +
    '-Description ((@(''none'') + @($own | ForEach-Object TaskName)) -join [char]124)); ' +
    '$own | Disable-ScheduledTask';

var
  TasksAreOff: Boolean;

function Quoted(Text: String): String;
begin
  Result := Text;
  StringChangeEx(Result, '''', '''''', True);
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
  Result := FmtMessage(PutBackOldVersion, [Quoted(ExpandConstant('{app}')), OldVersion]) +
    FmtMessage(TurnOnTasks, [SafetyTask]);
end;

procedure HoldTasks;
begin
  TasksAreOff := True;
  RunPowerShell(TurnOnScript);
  RunPowerShell(FmtMessage(TurnOffTasks, [Quoted(ExpandConstant('{app}')), Quoted(TurnOnScript), SafetyTask,
    MinutesUntilSafety]));
end;

procedure ReleaseTasks;
begin
  if TasksAreOff and NewVersionIsComplete then
    RunPowerShell(FmtMessage(TurnOnTasks, [SafetyTask]))
  else if TasksAreOff then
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
