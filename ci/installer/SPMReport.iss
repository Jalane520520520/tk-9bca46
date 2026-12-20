; 振动测量报告 · 安装包（v1.11）。客户双击就装：装到自己的用户目录，不要管理员。
; 用法（在 ci 目录）：iscc installer\SPMReport.iss   源 = app\dist\振动测量报告（PyInstaller onedir）
; 客户自己的文件（证书、账号、设置）不在包里，所以升级、重装都不会覆盖。
; Generated only after the offline runtime signatures have been verified.
#ifndef NoRuntimes
#include "runtime_hashes.iss"
#endif
; 版本号只写在 spm_report\_version.py 里（SemVer），这里读那一行引号里的数
#define VerFile FileOpen(AddBackslash(SourcePath) + "..\app\spm_report\_version.py")
#define VerLine FileRead(VerFile)
#expr FileClose(VerFile)
#define VerTail Copy(VerLine, Pos('"', VerLine) + 1)
#define AppVer Copy(VerTail, 1, Pos('"', VerTail) - 1)
#if Ver != 0x06070400
  #error 要用 Inno Setup 6.7.4 打包
#endif
[Setup]
AppId={{9AAA5507-6388-429C-A8B9-1B7A05D57C65}
AppName=振动测量报告
AppVersion={#AppVer}
AppPublisher=振动测量报告
DefaultDirName={localappdata}\Programs\SPMReport
DefaultGroupName=振动测量报告
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
OutputDir=..\out
; 测试版（/DNoRuntimes，11-24）：不带离线运行时，名字和正式包分开
#ifdef NoRuntimes
OutputBaseFilename=振动测量报告_测试版_安装
#else
OutputBaseFilename=振动测量报告_安装
#endif
Compression=lzma2
SolidCompression=yes
UninstallDisplayName=振动测量报告
; 软件在后台运行（没有黑窗口）：装新版、卸载前先把它关掉
CloseApplications=force
SetupIconFile=..\app\spm.ico
UninstallDisplayIcon={app}\振动测量报告.exe
ArchitecturesAllowed=x64

; 中文语言文件随包带着（打包机的 Inno Setup 没带它，11-02 安装向导出成了英文）
[Languages]
Name: "zh"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "桌面快捷方式"

; 11-27 改名（客户「exe 重命名」）：旧版程序叫 SPMReport.exe，升级时删掉，不留两个程序。目录/AppId 不改，客户证书、账号、设置还在原处
[InstallDelete]
Type: files; Name: "{app}\SPMReport.exe"

[Files]
; Extract prerequisites before application data (solid compression).
#ifndef NoRuntimes
Source: "runtimes\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; Flags: dontcopy noencryption
Source: "runtimes\ndp48-x86-x64-allos-enu.exe"; Flags: dontcopy noencryption
Source: "install_runtime.ps1"; Flags: dontcopy noencryption
#endif
; notes、sql 文件夹和钥匙永远不进安装包（Jalane 12-18，工单 54）；tests/test_package_contents.py 检查
Source: "..\app\dist\振动测量报告\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "ui_settings.json,license.lic,users.json,settings.ini,license_state.json,last_seen.json,report_db.json,machine_id.json,pc_hardware_uuid.json,机器码.txt,license_旧.lic,report.ini,\notes,\sql,*.pem,*.key"
; 现场用记事本改 report.ini：只在第一次装时放，升级不覆盖
Source: "..\app\dist\振动测量报告\report.ini"; DestDir: "{app}"; Flags: onlyifdoesntexist
; ui_settings.json（界面里改的表头、报警线）不随包带：新装没有任何报警值（Jalane 12-18，工单 48）

Source: "..\app\spm.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\振动测量报告"; Filename: "{app}\振动测量报告.exe"; WorkingDir: "{app}"; IconFilename: "{app}\spm.ico"
Name: "{userdesktop}\振动测量报告"; Filename: "{app}\振动测量报告.exe"; WorkingDir: "{app}"; IconFilename: "{app}\spm.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\振动测量报告.exe"; Description: "现在打开"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM 振动测量报告.exe"; Flags: runhidden; RunOnceId: "StopSPM"

[Code]
var
  RestartNeeded: Boolean;

function HasDotNetAt(Root: Integer): Boolean;
var
  Release: Cardinal;
begin
  Result := False;
  if RegQueryDWordValue(Root,
    'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', Release) then
    Result := Release >= 394802;
end;

function HasDotNet: Boolean;
begin
  Result := HasDotNetAt(HKLM32);
  if IsWin64 then
    Result := Result or HasDotNetAt(HKLM64);
end;

function HasWebViewAt(Root: Integer): Boolean;
var
  Version: String;
  I, Part, Digits: Integer;
  NonZero: Boolean;
begin
  Result := False;
  if not RegQueryStringValue(Root,
    'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
    'pv', Version) then Exit;
  { Require numeric dotted components and a version greater than zero. }
  Part := 0;
  Digits := 0;
  NonZero := False;
  for I := 1 to Length(Version) do begin
    if (Version[I] >= '0') and (Version[I] <= '9') then begin
      Digits := Digits + 1;
      if Version[I] <> '0' then NonZero := True;
    end else if Version[I] = '.' then begin
      if Digits = 0 then Exit;
      Part := Part + 1;
      Digits := 0;
    end else Exit;
  end;
  Result := NonZero and (Digits > 0) and (Part = 3);
end;

function HasWebView: Boolean;
begin
  Result := HasWebViewAt(HKCU32) or HasWebViewAt(HKLM32);
  if IsWin64 then
    Result := Result or HasWebViewAt(HKCU64) or HasWebViewAt(HKLM64);
end;

#ifndef NoRuntimes
function InstallRuntime(Kind, FileName, ExpectedHash: String): String;
var
  Code: Integer;
  Params: String;
begin
  Result := '';
  try
    ExtractTemporaryFile(FileName);
    ExtractTemporaryFile('install_runtime.ps1');
    if CompareText(GetSHA256OfFile(ExpandConstant('{tmp}\') + FileName), ExpectedHash) <> 0 then begin
      Result := '离线运行组件校验失败，安装已停止。请联系我们更换安装包。';
      Exit;
    end;
    Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{tmp}\install_runtime.ps1') + '" -Kind ' + Kind +
      ' -ExpectedHash ' + ExpectedHash;
    if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      Params, ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, Code) then begin
      Result := '无法启动运行组件安装，安装已停止。错误：' + IntToStr(Code);
      Exit;
    end;
    if (Code = 3010) or (Code = 1641) then begin
      RestartNeeded := True;
      Result := '运行组件需要重启电脑才能生效。请先保存工作，自行重启后重新运行本安装包；本程序不会自动重启。';
    end else if Code <> 0 then
      Result := '运行组件安装失败或已取消，安装已停止。错误：' + IntToStr(Code);
  except
    Result := '无法提取或校验离线运行组件，安装已停止。请联系我们。';
  end;
end;

#endif
function CheckPrerequisites: String;
var
  MissingDotNet, MissingWebView: Boolean;
begin
  Result := '';
  { Do not offer an automatic reboot or silently continue after 3010/1641. }
  if RestartNeeded then begin
    Result := '请先保存工作并自行重启电脑，然后重新运行本安装包。';
    Exit;
  end;
  MissingDotNet := not HasDotNet;
  MissingWebView := not HasWebView;
  if not (MissingDotNet or MissingWebView) then Exit;
#ifdef NoRuntimes
  if MissingDotNet then Result := '.NET 4.8 ';
  if MissingWebView then Result := Result + 'WebView2';
  Result := '本测试版没有带运行组件，这台电脑缺少 ' + Result + '，安装已停止，没有改动这台电脑。请联系我们换正式安装包。';
  Exit;
#else
  if WizardSilent then begin
    Result := '缺少桌面运行组件。请交互运行安装包并确认安装组件；静默模式不会自行安装或提权。';
    Exit;
  end;
  if MsgBox('桌面窗口缺少运行组件。是否使用随包的微软离线安装程序补齐？' + #13#10 +
    'WebView2 将为当前用户安装；如缺少 .NET，将弹出系统管理员授权。' + #13#10 +
    '不会自动重启，取消则停止安装。', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then begin
    Result := '已取消安装运行组件，应用程序尚未安装或升级。';
    Exit;
  end;
  if MissingDotNet then begin
    Result := InstallRuntime('dotnet', 'ndp48-x86-x64-allos-enu.exe', '{#DotNetSHA256}');
    if Result <> '' then Exit;
    if not HasDotNet then begin
      Result := '.NET 安装后仍未检测到所需版本，安装已停止。请联系我们。';
      Exit;
    end;
  end;
  if MissingWebView then begin
    Result := InstallRuntime('webview2', 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe', '{#WebViewSHA256}');
    if Result <> '' then Exit;
    if not HasWebView then
      Result := 'WebView2 安装后仍未检测到运行时，安装已停止。请联系我们。';
  end;
#endif
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := CheckPrerequisites;
  { 前置条件都满足才动这台电脑：关掉还在跑的旧版 SPMReport.exe，[InstallDelete] 才删得掉它；
    也关掉在跑的 振动测量报告.exe，不然替换它时「拒绝访问」→ 安装回滚（11-28 无影 exit 5） }
  if Result = '' then
  begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SPMReport.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM 振动测量报告.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end;
end;
