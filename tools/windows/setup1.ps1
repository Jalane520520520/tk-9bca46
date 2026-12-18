$ErrorActionPreference = "Continue"
Write-Output "== python"
$p = Start-Process C:\work\py.exe -ArgumentList "/quiet","InstallAllUsers=1","PrependPath=1","TargetDir=C:\Python312","Include_test=0" -Wait -PassThru
Write-Output ("python installer exit " + $p.ExitCode)
Write-Output (Test-Path C:\Python312\python.exe)
Write-Output "== odbc"
curl.exe -L -sS -m 120 -o C:\work\odbc.msi "https://go.microsoft.com/fwlink/?linkid=2249004"
(Get-Item C:\work\odbc.msi).Length
$q = Start-Process msiexec.exe -ArgumentList "/i","C:\work\odbc.msi","/quiet","/norestart","IACCEPTMSODBCSQLLICENSETERMS=YES" -Wait -PassThru
Write-Output ("odbc exit " + $q.ExitCode)
Write-Output "== sql media download"
$s = Start-Process C:\work\ssei.exe -ArgumentList "/ACTION=Download","/MEDIAPATH=C:\work\sqlmedia","/MEDIATYPE=Core","/QUIET","/IACCEPTSQLSERVERLICENSETERMS" -Wait -PassThru
Write-Output ("ssei exit " + $s.ExitCode)
Get-ChildItem C:\work\sqlmedia -ErrorAction SilentlyContinue | Select Name,Length
