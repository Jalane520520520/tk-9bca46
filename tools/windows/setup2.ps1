$ErrorActionPreference = "Continue"
Write-Output "== sql express install (basic: downloads from microsoft)"
$s = Start-Process C:\work\ssei.exe -ArgumentList "/ACTION=Install","/QUIET","/IACCEPTSQLSERVERLICENSETERMS","/ENU" -Wait -PassThru
Write-Output ("ssei exit " + $s.ExitCode)
Get-Service | Where-Object { $_.Name -like "MSSQL*" -or $_.Name -like "SQLBrowser*" } | Format-Table Name,Status -Auto
