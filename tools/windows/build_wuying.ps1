# 在无影上从源码打包 振动测量报告.exe + 发证工具.exe（照 win_test/lic16.yml 第 16–39 行，只把 pip 源换成阿里云）。
# 由 tools/build_on_wuying.py 调用；工作目录 C:\spm\W；结果写 out\build_result.json。存成 UTF-8 带 BOM（PowerShell 5.1 才认中文）。
# 每一步都查是否成功，失败就停并写 ok=false 和失败的那一步（审查 10-28：失败的打包不许报成功）。
param([string]$RunId = "", [switch]$Release, [switch]$BuildOnly, [switch]$NoRuntimes, [string]$WorkRoot = "C:\spm\W")
# -NoRuntimes（11-24）：测试版安装包，不带离线运行时、不验运行时文件，名字 振动测量报告_测试版_安装.exe；只许配 -BuildOnly。
# -Release（v1.11）：正式版。不生成、不换钥匙，只认 license.py 里写死的正式公钥；再用 Inno Setup 打安装包，并在本机静默装一遍、升级一遍来验。
$ErrorActionPreference = "Continue"
$s = Get-Date
$r = [ordered]@{ run_id = $RunId; release = [bool]$Release; no_runtimes = [bool]$NoRuntimes; installer = $false; install_ok = $false; upgrade_keeps_users = $false; ok = $false; step = ""; spmreport_exe = $false; tool_exe = $false; no_license_msg = ""; secs = 0 }
function Done { $r.secs = [int]((Get-Date) - $s).TotalSeconds; $r | ConvertTo-Json | Out-File (Join-Path $WorkRoot 'out\build_result.json') -Encoding UTF8; if ($r.ok) { exit 0 } else { exit 1 } }
function Fail($step) { $r.step = $step; Done }
# Reject the shared legacy root even when -BuildOnly is invoked directly.
if ($BuildOnly -and ($WorkRoot -notmatch '^C:\\spm_build_[a-f0-9]{32}$')) { throw 'BuildOnly requires a unique C:\spm_build_<uuid> workspace' }
if ($NoRuntimes -and -not $BuildOnly) { throw 'NoRuntimes requires BuildOnly' }
Set-Location -LiteralPath $WorkRoot -ErrorAction Stop
New-Item -ItemType Directory -Force vendor, out | Out-Null
$Python = 'python'
# Python 版本和 .python-version 一致，不一致就停（可复现优先）
if ((& $Python -c "import platform; print(platform.python_version())") -ne '3.12.8') { Fail 'python: 要 3.12.8' }
if ($BuildOnly) {
  & $Python -m venv .build-venv
  if ($LASTEXITCODE) { Fail 'venv' }
  $Python = Join-Path $WorkRoot '.build-venv\Scripts\python.exe'
}
& $Python -m pip install -q --disable-pip-version-check -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com --require-hashes -r app/requirements.txt
if ($LASTEXITCODE) { Fail "pip" }
if ($Release) {
  if (-not (Select-String -Path app/spm_report/license.py -SimpleMatch "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw=" -Quiet)) { Fail "release: 正式公钥不在 license.py" }
} else {
  & $Python app/tools/license_tool.py --cli newkey --out vendor/key.pem --log out/newkey.json
  if ($LASTEXITCODE) { Fail "newkey" }
  $pub = (Get-Content out/newkey.json -Raw -Encoding UTF8 | ConvertFrom-Json).pub
  if (-not $pub) { Fail "newkey: no public key" }
  & $Python patch_key.py $pub
  if ($LASTEXITCODE) { Fail "patch_key" }
  if (-not (Select-String -Path app/spm_report/license.py -SimpleMatch $pub -Quiet)) { Fail "patch_key: key not in license.py" }
}
Set-Location app
& $Python -m PyInstaller --noconfirm --onedir --windowed --icon spm.ico --name 振动测量报告 --collect-submodules spm_report run_web.py | Select-Object -Last 2
if ($LASTEXITCODE) { Fail "pyinstaller 振动测量报告" }
$d = "dist/振动测量报告"
Copy-Item -Recurse notes,sql $d; New-Item -ItemType Directory -Force "$d/pictures" | Out-Null
Copy-Item report.ini,ui_settings.json,settings.example.ini,queries.sql $d
& $Python -m PyInstaller --noconfirm --onefile --windowed --icon spm.ico --add-data "spm.ico;." --name 发证工具 --paths . --collect-submodules spm_report tools/license_tool.py | Select-Object -Last 2
if ($LASTEXITCODE) { Fail "pyinstaller 发证工具" }
Copy-Item "dist/发证工具.exe" ../vendor/
Set-Location -LiteralPath $WorkRoot -ErrorAction Stop
if ($Release) {
  # 安装包：找 ISCC（Inno Setup 6，装在系统或用户目录都行）
  $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { Fail "iscc: 没装 Inno Setup 6" }
  if (-not $NoRuntimes) { powershell -NoProfile -ExecutionPolicy Bypass -File installer\prepare_runtimes.ps1; if ($LASTEXITCODE) { Fail 'runtime verification' } }
  $isccArgs = @(); if ($NoRuntimes) { $isccArgs += '/DNoRuntimes' }
  & $iscc @isccArgs installer\SPMReport.iss | Select-Object -Last 3
  if ($LASTEXITCODE) { Fail "iscc" }
  $setup = if ($NoRuntimes) { "out\振动测量报告_测试版_安装.exe" } else { "out\振动测量报告_安装.exe" }
  $r.installer = Test-Path $setup
  if (-not $r.installer) { Fail "installer missing" }
  if ($BuildOnly) {
    $r.build_only = $true
    $r.spmreport_exe = Test-Path 'app\dist\振动测量报告\振动测量报告.exe'
    $r.tool_exe = Test-Path 'vendor\发证工具.exe'
    if (-not ($r.spmreport_exe -and $r.tool_exe)) { Fail 'exe missing' }
    $r.ok = $true
    Done
  }
  # 像客户一样装：普通用户、静默；装好的程序不放证书启动要出机器码
  $inst = "$env:LOCALAPPDATA\Programs\SPMReport"
  Get-Process SPMReport, 振动测量报告 -ErrorAction SilentlyContinue | Stop-Process -Force
  try {
    $install = Start-Process $setup -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait -PassThru -ErrorAction Stop
    if ($install.ExitCode -ne 0) { throw "install exit $($install.ExitCode)" }
    if (-not (Test-Path "$inst\振动测量报告.exe")) { throw 'installed exe missing' }
    $expectedHash = (Get-FileHash 'app\dist\振动测量报告\振动测量报告.exe' -Algorithm SHA256 -ErrorAction Stop).Hash
    if ((Get-FileHash "$inst\振动测量报告.exe" -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expectedHash) { throw 'installed binary differs from this build' }
    $r.install_ok = $true
  } catch { Fail ("install: " + $_.Exception.Message) }
  # Never overwrite a leftover recovery file. Restore the real account file even on probe failure.
  $had = Test-Path "$inst\users.json"
  if (Test-Path "$inst\users_backup.json") { Fail 'account backup already exists' }
  try {
    if ($had) { Copy-Item "$inst\users.json" "$inst\users_backup.json" -ErrorAction Stop }
  } catch { Fail 'account backup failed' }
  $probeError = ''
  try {
    '{"marker":1}' | Set-Content "$inst\users.json" -ErrorAction Stop
    $upgrade = Start-Process $setup -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait -PassThru -ErrorAction Stop
    if ($upgrade.ExitCode -ne 0) { throw "upgrade exit $($upgrade.ExitCode)" }
    if ((Get-FileHash "$inst\振动测量报告.exe" -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expectedHash) { throw 'installed binary differs from this build' }
    $r.upgrade_keeps_users = ((Get-Content "$inst\users.json" -Raw -ErrorAction Stop) -match '"marker":1')
    if (-not $r.upgrade_keeps_users) { throw 'upgrade overwrote users.json' }
  } catch { $probeError = $_.Exception.Message }
  finally {
    try {
      if ($had) { Move-Item "$inst\users_backup.json" "$inst\users.json" -Force -ErrorAction Stop } else { Remove-Item "$inst\users.json" -Force -ErrorAction Stop }
      if ($had -and (Test-Path "$inst\users_backup.json")) { throw 'account restore did not complete' }
    } catch { $probeError = 'account restore failed; preserve users_backup.json for recovery' }
  }
  if ($probeError) { Fail $probeError }
  $exe = "$inst\振动测量报告.exe"
} else {
  $exe = "app\dist\振动测量报告\振动测量报告.exe"
}
$r.spmreport_exe = Test-Path $exe
$r.tool_exe = Test-Path "vendor\发证工具.exe"
if (-not ($r.spmreport_exe -and $r.tool_exe)) { Fail "exe missing" }
if ($BuildOnly) {
  $r.build_only = $true
  $r.ok = $true
  Done
}
# 不放证书直接启动，抓前 200 字（它可能开窗口不退出：15 秒后关掉）
$p = Start-Process $exe -PassThru -RedirectStandardOutput out\nolic.txt -RedirectStandardError out\nolic_err.txt -WorkingDirectory (Split-Path $exe)
Start-Sleep 15; if (-not $p.HasExited) { Stop-Process $p -Force }
# 程序按系统代码页输出（中文 Windows = GBK），所以用 Default 读
$msg = ((Get-Content out\nolic.txt, out\nolic_err.txt -Raw -Encoding Default -ErrorAction SilentlyContinue) -join " ")
if ($msg.Length -gt 200) { $msg = $msg.Substring(0, 200) }
$r.no_license_msg = "$msg"
$r.ok = $true
Done
