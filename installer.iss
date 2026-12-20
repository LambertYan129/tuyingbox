#ifndef AppRoot
  #error "Pass /DAppRoot=<absolute path to the clean portable app>"
#endif
#ifndef OutputRoot
  #error "Pass /DOutputRoot=<absolute path to the release folder>"
#endif
#define AppVer "1.3.1"
#define AppExe "图影盒.exe"

[Setup]
AppId=TuYingBox
AppName=图影盒
AppVersion={#AppVer}
AppVerName=图影盒 v{#AppVer}
AppPublisher=TuYingBox
AppPublisherURL=https://github.com/LambertYan129/tuyingbox
AppUpdatesURL=https://github.com/LambertYan129/tuyingbox/releases
VersionInfoVersion={#AppVer}.0
VersionInfoDescription=图影盒安装程序
UninstallDisplayName=图影盒
UninstallDisplayIcon={app}\{#AppExe}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\TuYingBox
DefaultGroupName=图影盒
DisableProgramGroupPage=yes
DisableDirPage=no
DirExistsWarning=no
AllowRootDirectory=no
UsePreviousAppDir=yes
AllowUNCPath=no
WizardStyle=modern
SetupIconFile=assets\app.ico
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no
RestartApplications=no
OutputDir={#OutputRoot}
OutputBaseFilename=TuYingBox-Setup-v{#AppVer}

[Languages]
Name: "zhcn"; MessagesFile: "installer\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "在桌面创建快捷方式"; GroupDescription: "快捷方式"

[Files]
Source: "{#AppRoot}\*"; DestDir: "{app}"; Excludes: ".tu-update\*,settings.json,history.json,installed.flag,*.log,*.key,*.pfx,update-private.pem,unins*.exe,unins*.dat"; Flags: ignoreversion recursesubdirs createallsubdirs

[INI]
Filename: "{app}\installed.flag"; Section: "TuYingBox"; Key: "InstallType"; String: "User"; Flags: uninsdeletesectionifempty uninsdeleteentry

[Icons]
Name: "{group}\图影盒"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{userdesktop}\图影盒"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "启动图影盒"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent; Check: HasWebView

[UninstallDelete]
Type: files; Name: "{app}\installed.flag"

[Code]
const
  EdgeClient = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebViewUrl = 'https://developer.microsoft.com/microsoft-edge/webview2/#download';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

function WebViewPresent(RootKey: Integer): Boolean;
var
  InstalledVersion: String;
begin
  Result := RegQueryStringValue(RootKey, EdgeClient, 'pv', InstalledVersion) and
    (InstalledVersion <> '') and (InstalledVersion <> '0.0.0.0');
end;

function HasWebView: Boolean;
begin
  Result := WebViewPresent(HKLM32) or WebViewPresent(HKCU32) or WebViewPresent(HKCU64);
end;

procedure InitializeWizard();
var
  Status: Integer;
begin
  if (not WizardSilent) and (not HasWebView) then
    if MsgBox('图影盒需要 Microsoft Edge WebView2 运行时。暂未检测到该组件。' + #13#10 +
              '是否打开微软官网下载并安装 Evergreen Runtime？稍后安装也可以。',
              mbConfirmation, MB_YESNO) = IDYES then
      ShellExecAsOriginalUser('open', WebViewUrl, '', '', SW_SHOWNORMAL, ewNoWait, Status);
end;

function IsEmptyFolder(const Folder: String): Boolean;
var
  Entry: TFindRec;
begin
  Result := True;
  if FindFirst(AddBackslash(Folder) + '*', Entry) then
  try
    repeat
      if (Entry.Name <> '.') and (Entry.Name <> '..') then begin
        Result := False;
        Exit;
      end;
    until not FindNext(Entry);
  finally
    FindClose(Entry);
  end;
end;

function OpenForWrite(const Name: String; Access, Sharing, Security, Creation, Flags, Template: LongWord): Integer;
  external 'CreateFileW@kernel32.dll stdcall';
function ReleaseHandle(Handle: Integer): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function InUse(const Name: String): Boolean;
var
  Handle: Integer;
begin
  Result := False;
  if not FileExists(Name) then Exit;
  Handle := OpenForWrite(Name, $40000000, 0, 0, 3, 0, 0);
  if Handle = -1 then
    Result := True
  else
    ReleaseHandle(Handle);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Folder, DataFolder, ExeName: String;
  CurrentVersion, SetupVersion: Int64;
begin
  Folder := AddBackslash(ExpandFileName(ExpandConstant('{app}')));
  DataFolder := AddBackslash(ExpandConstant('{localappdata}\TuYingBox'));
  ExeName := Folder + '{#AppExe}';
  Result := '请选择单独的空文件夹，或已有图影盒安装版所在目录。不能直接覆盖便携版和个人数据。';
  if (Length(Folder) < 4) or (Pos(Uppercase(DataFolder), Uppercase(Folder)) = 1) then Exit;
  if DirExists(Folder) and (not IsEmptyFolder(Folder)) then begin
    if not (FileExists(Folder + 'installed.flag') and FileExists(ExeName) and
            FileExists(Folder + 'update-manifest.json')) then Exit;
    if InUse(ExeName) or InUse(Folder + 'media-core.exe') then begin
      Result := '请先完成正在运行的任务，并从系统托盘完全退出图影盒后重试。';
      Exit;
    end;
    if GetPackedVersion(ExeName, CurrentVersion) and
       StrToVersion('{#AppVer}.0', SetupVersion) and
       (ComparePackedVersion(CurrentVersion, SetupVersion) > 0) then begin
      Result := '已安装更高版本，请使用最新的安装包。';
      Exit;
    end;
  end;
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Startup: String;
begin
  if (CurUninstallStep = usUninstall) and RegQueryStringValue(HKCU, RunKey, 'TuYingBox', Startup) then
    if CompareText(RemoveQuotes(Startup), ExpandConstant('{app}\{#AppExe}')) = 0 then
      RegDeleteValue(HKCU, RunKey, 'TuYingBox');
end;
