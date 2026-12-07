#ifndef AppVersion
  #define AppVersion "1.0.12"
#endif
[Setup]
AppId={{CAAC4902-6F23-4F9F-9836-A90AC45BFA76}
AppName=MotionPing
AppVersion={#AppVersion}
AppPublisher=JIMHUB STUDIOS
AppPublisherURL=https://github.com/jimhatesyou/MotionPing
AppSupportURL=https://github.com/jimhatesyou/MotionPing/issues
AppUpdatesURL=https://github.com/jimhatesyou/MotionPing/releases
DefaultDirName={localappdata}\Programs\MotionPing
DefaultGroupName=MotionPing
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=MotionPing_Setup_v{#AppVersion}
SetupIconFile=MotionPing.ico
UninstallDisplayIcon={app}\MotionPing.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupMutex=MotionPing.Setup.CAAC4902-6F23-4F9F-9836-A90AC45BFA76
CloseApplications=yes
RestartApplications=no
DisableStartupPrompt=yes
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "dist\MotionPing\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\MotionPing"; Filename: "{app}\MotionPing.exe"
Name: "{autodesktop}\MotionPing"; Filename: "{app}\MotionPing.exe"; Tasks: desktopicon
[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "MotionPing"; Flags: uninsdeletevalue
[Run]
Filename: "{app}\MotionPing.exe"; Parameters: "--installed"; Description: "Launch MotionPing"; Flags: nowait postinstall skipifsilent
Filename: "{app}\MotionPing.exe"; Parameters: "--updated"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent; Check: IsUpdate
[Code]
function OpenProcess(dwDesiredAccess: LongWord; bInheritHandle: Boolean; dwProcessId: LongWord): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(hHandle: THandle; dwMilliseconds: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function IsUpdate(): Boolean;
begin
  Result := StrToIntDef(ExpandConstant('{param:MOTIONPINGUPDATEPID|0}'), 0) > 0;
end;
function InitializeSetup(): Boolean;
var Pid, ErrorCode: Integer; H: THandle; Status: LongWord;
begin
  Result := True;
  Pid := StrToIntDef(ExpandConstant('{param:MOTIONPINGUPDATEPID|0}'), 0);
  if Pid > 0 then begin
    H := OpenProcess($00100000, False, Pid);
    if H = 0 then begin
      ErrorCode := DLLGetLastError;
      { An exited process ID is invalid. Other errors leave its state unknown. }
      Result := ErrorCode = 87;
      if not Result then Log(Format('Cannot open MotionPing process %d (Windows error %d); installation cancelled.', [Pid, ErrorCode]));
    end else begin
      Log(Format('Waiting for MotionPing process %d to exit.', [Pid]));
      Status := WaitForSingleObject(H, 120000);
      ErrorCode := DLLGetLastError;
      CloseHandle(H);
      Result := Status = 0;
      if Status = 258 then Log('MotionPing did not exit within 120 seconds; installation cancelled.')
      else if not Result then Log(Format('Waiting for MotionPing failed (status %d, Windows error %d); installation cancelled.', [Integer(Status), ErrorCode]));
    end;
  end;
end;
