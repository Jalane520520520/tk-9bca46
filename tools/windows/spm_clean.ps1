# 一键清除 SPM 旧版（用户 11-03）。测试机专用，绝不进客户包：它会清掉账号和证书日期记录。
# 双击同文件夹的「清除SPM.bat」。-List 只列出，不动。不碰自己所在的文件夹，也不碰 SPM 以外的东西。
param([switch]$List)
$desk = [Environment]::GetFolderPath('Desktop')
$uninstKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{9AAA5507-6388-429C-A8B9-1B7A05D57C65}_is1"
$regKey = "HKCU:\Software\SPMReport"

function Find-OldFolders {
  # 看里面装的东西认，名字不算：旧包文件夹名字可能是乱码
  Get-ChildItem $desk -Directory -Force | Where-Object {
    $_.FullName.TrimEnd('\') -ne $PSScriptRoot.TrimEnd('\') -and
    ((Test-Path -LiteralPath (Join-Path $_.FullName 'SPMReport_安装.exe')) -or (Test-Path -LiteralPath (Join-Path $_.FullName '振动测量报告_安装.exe')) -or (Test-Path -LiteralPath (Join-Path $_.FullName '发证工具.exe')))
  } | ForEach-Object { $_.FullName }
}

function Find-Files {
  @("$env:LOCALAPPDATA\Programs\SPMReport", "$env:LOCALAPPDATA\SPMReport", "$env:ProgramData\SPMReport",
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\振动测量报告",
    "$desk\振动测量报告.lnk", "$desk\打开报告.url") + @(Find-OldFolders)
}

function Find-Left {
  @(Find-Files) + @($regKey, $uninstKey) | Where-Object { Test-Path -LiteralPath $_ }
}

if ($List) {
  Write-Host "会清除这些："
  Find-Left | ForEach-Object { Write-Host "  $_" }
  exit 0
}

Write-Host "正在清除 SPM 旧版..."
Get-Process -Name SPMReport, 振动测量报告, 发证工具 -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 1

# 先走程序自己的卸载；卸载程序会把自己复制到临时目录再跑，所以等它的文件消失
$unins = (Get-ItemProperty -LiteralPath $uninstKey -ErrorAction SilentlyContinue).UninstallString
if ($unins) {
  $exe = $unins.Trim('"')
  if (Test-Path -LiteralPath $exe) {
    # 不用 -Wait：远程通道里静默安装/卸载的进程会一直不退（11-03 cs 空等 30 分钟）
    Start-Process $exe -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    for ($i = 0; $i -lt 60 -and (Test-Path -LiteralPath $exe); $i++) { Start-Sleep 1 }
  }
}

# 卸载程序只删它装的文件：证书、账号、设置还在，全部移到备份文件夹（不用回收站：SSH 里它报成功、实际永久删除，11-03 真机）
$backup = "C:\SPM_已清除\" + (Get-Date -Format 'MMdd_HHmmss')
$n = 0
foreach ($p in @(Find-Files)) {
  if (-not (Test-Path -LiteralPath $p)) { continue }
  $n++
  New-Item -ItemType Directory -Force $backup | Out-Null
  $to = Join-Path $backup ("{0:d2}_{1}" -f $n, (Split-Path $p -Leaf))  # 序号：两处都叫 SPMReport
  for ($try = 0; $try -lt 3 -and (Test-Path -LiteralPath $p); $try++) {
    try {
      Move-Item -LiteralPath $p -Destination $to -ErrorAction Stop
      Add-Content -LiteralPath (Join-Path $backup '原位置.txt') -Value ("{0:d2}  {1}" -f $n, $p) -Encoding UTF8
    } catch { Start-Sleep 2 }
  }
}
# 注册表没法移：这两项只是这台测试机的日期记录和卸载登记
Remove-Item -LiteralPath $regKey -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $uninstKey -Recurse -Force -ErrorAction SilentlyContinue

$left = @(Find-Left)
if ($left.Count) {
  Write-Host "没清干净，还剩："
  $left | ForEach-Object { Write-Host "  $_" }
  exit 1
}
if ($n) { Write-Host "已清干净。旧版移到了 $backup ，需要可以找回。现在可以装新版了。" } else { Write-Host "本来就是干净的。现在可以装新版了。" }
exit 0
