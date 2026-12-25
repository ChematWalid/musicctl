{ The version before is kept beside the new one until that is complete. A setup that fails, or that is ended, so leaves
  a musicctl that works: PutBackOldVersion runs at its end, or in the safety task of tasks.pas. Inno Setup comes to
  ssPostInstall only after the section Run, whose first entry turns the tasks on: the old version is forgotten before. }
const
  PartsOfAVersion = '_internal|musicctl.exe|musicctl-gui.exe';
  OldVersion = 'old-version';
  FormerVersion = 'former-version';
  TriesToMove = 20;
  MillisecondsBetweenTries = 500;
  PutBackOldVersion =
    '$old = ''%1\%2''; if (Test-Path -LiteralPath $old) { ' +
    '@(Get-ChildItem -LiteralPath $old) | ForEach-Object { $place = [IO.Path]::Combine(''%1'', $_.Name); ' +
    'Remove-Item -LiteralPath $place -Recurse -Force -ErrorAction SilentlyContinue; ' +
    '[IO.Directory]::Move($_.FullName, $place) }; [IO.Directory]::Delete($old) }; ';

var
  NewVersionIsComplete: Boolean;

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
  DelTree(InApp(FormerVersion), True, True, True);
  Result := CreateDir(InApp(OldVersion));
  Parts := StringSplit(PartsOfAVersion, ['|'], stAll);
  for I := 0 to GetArrayLength(Parts) - 1 do
    Result := Result and IsMovedAside(Parts[I]);
end;

procedure ForgetOldVersion;
begin
  NewVersionIsComplete := True;
  if IsMoved(OldVersion, FormerVersion) then
    DelTree(InApp(FormerVersion), True, True, True)
  else if not DelTree(InApp(OldVersion), True, True, True) then
    Log('Files of the version before are still in ' + InApp(OldVersion));
end;
