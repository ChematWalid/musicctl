type
  TOffer = record
    Name, State, Text: String;
  end;

var
  ProgramsPage: TInputOptionWizardPage;
  ProgramsBar: TNewProgressBar;
  CancelPrograms: TNewButton;
  Offers: array of TOffer;
  OffersAreRead, WereAnswered, IsStopped: Boolean;
  Asked, Reason: String;

function EnableWindow(Window: HWND; Enable: Integer): Integer;
external 'EnableWindow@user32.dll stdcall';
function FocusWindow(Window: HWND): HWND;
external 'SetFocus@user32.dll stdcall';

function AskMusicctl(Options: String; var Lines: TArrayOfString): Boolean;
var
  Output: TExecOutput;
  Code, I: Integer;
begin
  Result := False;
  try
    Result := ExecAndCaptureOutput(ExpandConstant('{app}\musicctl.exe'), 'setup ' + Options, '', SW_HIDE,
      ewWaitUntilTerminated, Code, Output) and (Code = 0);
    Log('musicctl setup ' + Options + ' ended with ' + IntToStr(Code));
    Lines := Output.StdOut;
    for I := 0 to GetArrayLength(Output.StdErr) - 1 do
      Log(Output.StdErr[I]);
  except
    Log('musicctl did not answer: ' + GetExceptionMessage);
  end;
end;

function TitleOf(Index: Integer): String;
begin
  Result := Copy(Offers[Index].Text, 1, Pos(',', Offers[Index].Text) - 1);
end;

function IsMissing(Index: Integer): Boolean;
begin
  Result := Offers[Index].State <> 'installed';
end;

function IsChosen(Index: Integer): Boolean;
begin
  Result := IsMissing(Index) and ProgramsPage.Values[Index];
end;

function CountOf(Chosen: Boolean): Integer;
var
  I: Integer;
begin
  Result := 0;
  for I := 0 to GetArrayLength(Offers) - 1 do
    if IsMissing(I) and (IsChosen(I) or not Chosen) then
      Result := Result + 1;
end;

procedure ShowOffer(Index: Integer; Ticked: Boolean; More: String);
begin
  ProgramsPage.CheckListBox.ItemCaption[Index] := Offers[Index].Text + More;
  ProgramsPage.CheckListBox.ItemEnabled[Index] := IsMissing(Index) and (Offers[Index].State <> 'impossible');
  ProgramsPage.Values[Index] := Ticked;
end;

procedure ReadOffers;
var
  Lines, Fields: TArrayOfString;
  I, Count: Integer;
begin
  OffersAreRead := True;
  if not AskMusicctl('--programs', Lines) then
    exit;
  for I := 0 to GetArrayLength(Lines) - 1 do begin
    Fields := StringSplit(Lines[I], [#9], stAll);
    if GetArrayLength(Fields) = 3 then begin
      Count := GetArrayLength(Offers);
      SetArrayLength(Offers, Count + 1);
      Offers[Count].Name := Fields[0];
      Offers[Count].State := Fields[1];
      Offers[Count].Text := Fields[2];
      ProgramsPage.Add(Fields[2]);
      ShowOffer(Count, (Fields[1] = 'installed') or
        ((Fields[1] = 'needed') and (Pos(',' + Fields[0] + ',', Unticked) = 0)), '');
    end;
  end;
end;

procedure SaveUnticked;
begin
  RegWriteStringValue(HKCU, UninstallKey, UntickedValue, Unticked);
end;

procedure RememberUnticked;
var
  I: Integer;
begin
  Unticked := ',';
  for I := 0 to GetArrayLength(Offers) - 1 do
    if (Offers[I].State = 'needed') and not IsChosen(I) then
      Unticked := Unticked + Offers[I].Name + ',';
  SaveUnticked;
end;

procedure NameNextButton(Sender: TObject);
begin
  if CountOf(True) > 0 then
    WizardForm.NextButton.Caption := '&Install'
  else
    WizardForm.NextButton.Caption := SetupMessage(msgButtonNext);
end;

procedure StopAfterThisProgram(Sender: TObject);
begin
  IsStopped := True;
  CancelPrograms.Enabled := False;
  ProgramsPage.SubCaptionLabel.Caption := 'It stops after this program.';
end;

procedure ShowWork(Works: Boolean);
begin
  WizardForm.NextButton.Enabled := not Works;
  ProgramsPage.CheckListBox.Enabled := not Works;
  ProgramsBar.Visible := Works;
  CancelPrograms.Visible := Works;
  CancelPrograms.Enabled := Works;
  if Works then
    WizardForm.ActiveControl := CancelPrograms
  else
    WizardForm.ActiveControl := WizardForm.NextButton;
end;

procedure UndoThatSetupDisablesItsWindowsWhileItWaits;
begin
  EnableWindow(WizardForm.Handle, 1);
  FocusWindow(CancelPrograms.Handle);
end;

procedure HearMusicctl(const Line: String; const Error, FirstLine: Boolean);
begin
  Log(Line);
  if FirstLine then
    UndoThatSetupDisablesItsWindowsWhileItWaits;
  if Pos(Asked + ': ', Line) = 1 then
    Reason := Copy(Line, Length(Asked) + 3, Length(Line));
end;

function IsInstalledNow(Name: String): Boolean;
var
  Code: Integer;
begin
  Result := False;
  Asked := Name;
  Reason := '';
  try
    Result := ExecAndLogOutput(ExpandConstant('{app}\musicctl.exe'), 'setup --install ' + Name, '', SW_SHOWNORMAL,
      ewWaitUntilTerminated, Code, @HearMusicctl) and (Code = 0);
  except
    Log('musicctl did not answer: ' + GetExceptionMessage);
  end;
end;

procedure InstallOffer(Index: Integer);
begin
  if IsInstalledNow(Offers[Index].Name) then begin
    Offers[Index].State := 'installed';
    Offers[Index].Text := TitleOf(Index) + ', installed.';
    ShowOffer(Index, True, '');
  end else
    ShowOffer(Index, False, #13#10 + 'Not installed. ' + Reason);
end;

function InstallChosen: Boolean;
var
  I, Number, Count: Integer;
begin
  Result := True;
  IsStopped := False;
  Number := 0;
  Count := CountOf(True);
  ShowWork(True);
  for I := 0 to GetArrayLength(Offers) - 1 do
    if IsChosen(I) then begin
      if IsStopped then
        ShowOffer(I, False, '')
      else begin
        Number := Number + 1;
        ProgramsPage.SubCaptionLabel.Caption := 'Installing ' + TitleOf(I) + ' (' + IntToStr(Number) + ' of ' +
          IntToStr(Count) + '). This can take some minutes.';
        InstallOffer(I);
      end;
      Result := Result and not IsMissing(I);
    end;
  ShowWork(False);
  ProgramsPage.SubCaptionLabel.Caption := 'Not everything was installed. musicctl itself is, and its setup names ' +
    'what is missing.';
  NameNextButton(nil);
end;

procedure InitializeWizard;
begin
  ProgramsPage := CreateInputOptionPage(wpInstalling, 'Programs', 'What musicctl works with.',
    'What is ticked is installed now. It comes from winget, the package manager of Microsoft, or from its makers, ' +
    'and each program has a licence of its own. They stay when you uninstall musicctl, as other programs may use them.', False, True);
  ProgramsPage.CheckListBox.OnClickCheck := @NameNextButton;
  ProgramsBar := TNewProgressBar.Create(ProgramsPage);
  ProgramsBar.Parent := ProgramsPage.Surface;
  ProgramsBar.Style := npbstMarquee;
  ProgramsBar.Height := ScaleY(8);
  ProgramsBar.Width := ProgramsPage.SurfaceWidth;
  ProgramsBar.Top := ProgramsPage.SurfaceHeight - ProgramsBar.Height;
  ProgramsBar.Visible := False;
  ProgramsPage.CheckListBox.Height := ProgramsBar.Top - ScaleY(8) - ProgramsPage.CheckListBox.Top;
  CancelPrograms := TNewButton.Create(WizardForm);
  CancelPrograms.Parent := WizardForm.CancelButton.Parent;
  CancelPrograms.SetBounds(WizardForm.CancelButton.Left, WizardForm.CancelButton.Top, WizardForm.CancelButton.Width,
    WizardForm.CancelButton.Height);
  CancelPrograms.Anchors := WizardForm.CancelButton.Anchors;
  CancelPrograms.Caption := SetupMessage(msgButtonCancel);
  CancelPrograms.OnClick := @StopAfterThisProgram;
  CancelPrograms.Cancel := True;
  CancelPrograms.Visible := False;
end;

function ShouldSkipPage(Page: Integer): Boolean;
begin
  Result := False;
  if Page <> ProgramsPage.ID then
    exit;
  if not WizardSilent and not OffersAreRead then
    ReadOffers;
  Result := (GetArrayLength(Offers) = 0) or (ReplacesAVersion and (CountOf(False) = 0));
end;

function NextButtonClick(Page: Integer): Boolean;
begin
  Result := True;
  if (Page <> ProgramsPage.ID) or WizardSilent then
    exit;
  if not WereAnswered then
    RememberUnticked;
  WereAnswered := True;
  if CountOf(True) > 0 then
    Result := InstallChosen;
end;

procedure InstallNamed(Names: String);
var
  Lines: TArrayOfString;
  I: Integer;
begin
  StringChangeEx(Names, ',', ' ', True);
  AskMusicctl('--install ' + Names, Lines);
  for I := 0 to GetArrayLength(Lines) - 1 do
    Log(Lines[I]);
end;
