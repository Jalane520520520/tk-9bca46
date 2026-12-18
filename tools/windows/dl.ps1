$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force C:\work | Out-Null
$jobs = @(
  @{n="py.exe";   u="https://mirrors.huaweicloud.com/python/3.12.8/python-3.12.8-amd64.exe"},
  @{n="ssei.exe"; u="https://go.microsoft.com/fwlink/?linkid=866658"},
  @{n="odbc.msi"; u="https://go.microsoft.com/fwlink/?linkid=2249004"}
)
foreach ($j in $jobs) {
  $cmd = "curl.exe -L -sS -o C:\work\$($j.n) `"$($j.u)`" > C:\work\$($j.n).log 2>&1"
  Start-Process cmd.exe -WindowStyle Hidden -ArgumentList "/c", $cmd
}
"started"
