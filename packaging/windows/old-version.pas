{ The version before is kept beside the new one until that is complete. A setup that fails, or that is ended, so leaves
  a Tarab that works: PutBackOldVersion runs at its end, or in the safety task of tasks.pas. Inno Setup comes to
  ssPostInstall only after the section Run, whose first entry turns the tasks on: the old version is forgotten before.
  From the moment that the file IsReplaced is there the new version is complete, and the old one is only deleted. What
  could not be put back stays for another time, and the script leaves. Leave and Note are in tasks.pas. }
const
  PartsOfAVersion = '_internal|tarab.exe|tarab-gui.exe|musicctl.exe|musicctl-gui.exe';
  OldVersion = 'old-version';
  IsReplaced = 'old-version-is-replaced';
  TriesToMove = 20;
  MillisecondsBetweenTries = 500;
  PutBackOldVersion =
    '$old = ''%1\%2''; $replaced = ''%1\%3''; if (Test-Path -LiteralPath $replaced) { ' +
    'Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue; ' +
    'if (-not (Test-Path -LiteralPath $old)) { Remove-Item -LiteralPath $replaced -Force } ' +
    '} elseif (Test-Path -LiteralPath $old) { ' +
    '@(Get-ChildItem -LiteralPath $old) | ForEach-Object { $place = [IO.Path]::Combine(''%1'', $_.Name); ' +
    'Remove-Item -LiteralPath $place -Recurse -Force -ErrorAction SilentlyContinue; ' +
    '[IO.Directory]::Move($_.FullName, $place) }; ' +
    'if (@(Get-ChildItem -LiteralPath $old).Count) { Leave ''The version before is not back yet.'' }; ' +
    '[IO.Directory]::Delete($old); Note ''The version before is back.'' }; ';

function InApp(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

function IsMoved(Source, Target: String): Boolean;
var
  Tries: Integer;
begin
  Result := False;
  Tries := 0;
  while not Result and (Tries < TriesToMove) do begin
    Result := RenameFile(InApp(Source), InApp(Target));
    if not Result then
      Sleep(MillisecondsBetweenTries);
    Tries := Tries + 1;
  end;
end;

function IsMovedAside(Name: String): Boolean;
begin
  Result := not FileExists(InApp(Name)) and not DirExists(InApp(Name));
  if not Result then
    Result := IsMoved(Name, OldVersion + '\' + Name);
end;

function OldVersionIsKept: Boolean;
var
  Parts: TArrayOfString;
  I: Integer;
begin
  Result := CreateDir(InApp(OldVersion));
  if Result then
    DeleteFile(InApp(IsReplaced));
  Parts := StringSplit(PartsOfAVersion, ['|'], stAll);
  for I := 0 to GetArrayLength(Parts) - 1 do
    Result := Result and IsMovedAside(Parts[I]);
end;

procedure ForgetOldVersion;
begin
  SaveStringToFile(InApp(IsReplaced), '', False);
  if DelTree(InApp(OldVersion), True, True, True) then
    DeleteFile(InApp(IsReplaced))
  else
    Log('Files of the version before are still in ' + InApp(OldVersion));
end;
