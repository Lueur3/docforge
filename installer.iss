; Inno Setup 6 Script for DocForge
#define MyAppName "DocForge"
#define MyAppVersion GetStringFileInfo("dist\DocForge\DocForge.exe", "ProductVersion")
#if MyAppVersion == ""
  #error Build DocForge.exe with docforge.spec before compiling the installer
#endif
#define MyAppPublisher "Lueur3"
#define MyAppURL "https://github.com/Lueur3/docforge"
#define MyAppExeName "DocForge.exe"

[Setup]
AppId={{D0CF086E-7891-4D96-A6F7-4C75B10D701A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductTextVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=
OutputDir=dist
OutputBaseFilename=DocForge-Setup-{#MyAppVersion}
SetupIconFile=docforge\resources\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest


[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
english.SendToDesc=Add to "Send to" menu
russian.SendToDesc=Добавить в меню «Отправить» (SendTo)
english.RemoveData=Delete DocForge settings, presets, history and logs? Documents will be kept.
russian.RemoveData=Удалить настройки, пресеты, историю и журналы DocForge? Документы сохранятся.
english.RemoveMiKTeX=Delete the private MiKTeX installed by DocForge? Other programs may use it.
russian.RemoveMiKTeX=Удалить отдельный MiKTeX, установленный DocForge? Его могут использовать другие программы.
english.CleanupFailed=Removal stopped. Close DocForge, check %TEMP%\DocForge-cleanup.json and try again.
russian.CleanupFailed=Удаление остановлено. Закройте DocForge, проверьте %TEMP%\DocForge-cleanup.json и повторите попытку.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "sendto"; Description: "{cm:SendToDesc}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "docforge\resources\cleanup.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\DocForge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--install-sendto"; Tasks: sendto; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var Code: Integer;
begin
  if CurStep = ssPostInstall then
    if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      ExpandConstant('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{app}\cleanup.ps1" -Application "{app}" -Register'),
      '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      RaiseException('Cannot record the installation owner. See %TEMP%\DocForge-cleanup.json.');
end;

function RemovalOption(Name: String): Boolean;
var I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then Result := True;
end;

procedure CleanupInstallation;
var Code: Integer; Args: String;
begin
  Args := ExpandConstant('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{app}\cleanup.ps1" -Application "{app}"');
  if RemovalOption('/REMOVEDATA') then Args := Args + ' -RemoveData';
  if RemovalOption('/REMOVEMIKTEX') then Args := Args + ' -RemoveMiKTeX';
  if not UninstallSilent then begin
    if (not RemovalOption('/REMOVEDATA')) and (MsgBox(CustomMessage('RemoveData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = idYes) then
      Args := Args + ' -RemoveData';
    if not RemovalOption('/REMOVEMIKTEX') then
      if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Args + ' -CheckMiKTeX',
        '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) then
        if MsgBox(CustomMessage('RemoveMiKTeX'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = idYes then
          Args := Args + ' -RemoveMiKTeX';
  end;
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Args,
    '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then begin
    if not UninstallSilent then
      MsgBox(CustomMessage('CleanupFailed'), mbError, MB_OK);
    Abort;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  { Inno asks for confirmation after InitializeUninstall. Only clean up once confirmed. }
  if Step = usUninstall then CleanupInstallation;
  if Step = usPostUninstall then begin
    DeleteFile(ExpandConstant('{app}\.docforge-owner.json'));
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
