# 打包自检完调用（用户 11-03）：清掉旧版，把这次的包放进桌面一个新文件夹。测试机专用，绝不进客户包。
$ErrorActionPreference = 'Stop'
$desk = [Environment]::GetFolderPath('Desktop')
$setup = 'C:\spm\W\out\振动测量报告_安装.exe'
$tool = 'C:\spm\W\app\dist\发证工具.exe'
if (-not ((Test-Path -LiteralPath $setup) -and (Test-Path -LiteralPath $tool))) { Write-Output 'PUBLISH-FAIL no package'; exit 1 }

# 发证工具要用 key.pem，它不在打包目录：从现有的 SPM 文件夹读，没有就从备份读。
# 一份都没有就在动任何东西之前失败：清掉旧包以后再发现没钥匙就晚了（审查 11-03）
$found = @(Get-ChildItem $desk -Directory -Force | Sort-Object LastWriteTime -Descending | Where-Object {
  Test-Path -LiteralPath (Join-Path $_.FullName '发证工具.exe') } | ForEach-Object { Join-Path $_.FullName 'key.pem' })
$found += @(Get-ChildItem 'C:\SPM_已清除\*\*\key.pem' -Force -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | ForEach-Object { $_.FullName })
$key = $null
foreach ($f in $found) {
  if ((Test-Path -LiteralPath $f) -and (Get-Item -LiteralPath $f).Length -gt 0) { $key = [IO.File]::ReadAllBytes($f); break }
}
if (-not $key) { Write-Output 'PUBLISH-FAIL no key.pem anywhere, nothing was moved'; exit 1 }

& powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\spm_clean.ps1"
if ($LASTEXITCODE) { Write-Output 'PUBLISH-FAIL clean left something'; exit 1 }

$dir = Join-Path $desk ('SPM_待测_' + (Get-Date -Format 'MMdd_HHmm'))
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item -LiteralPath $setup, $tool -Destination $dir
Copy-Item -LiteralPath "$PSScriptRoot\spm_clean.ps1" -Destination $dir
Copy-Item -LiteralPath "$PSScriptRoot\spm_clean.bat" -Destination (Join-Path $dir '清除SPM.bat')
[IO.File]::WriteAllBytes((Join-Path $dir 'key.pem'), $key)

$a = (Get-FileHash -LiteralPath $setup).Hash; $b = (Get-FileHash -LiteralPath (Join-Path $dir (Split-Path $setup -Leaf))).Hash
$c = (Get-FileHash -LiteralPath $tool).Hash; $d = (Get-FileHash -LiteralPath (Join-Path $dir (Split-Path $tool -Leaf))).Hash
if ($a -ne $b -or $c -ne $d) { Write-Output 'PUBLISH-FAIL copy differs'; exit 1 }
Write-Output ('PUBLISHED setup=' + $a.Substring(0, 12) + ' tool=' + $c.Substring(0, 12) + ' stamp=' + (Split-Path $dir -Leaf).Substring(7))
exit 0
