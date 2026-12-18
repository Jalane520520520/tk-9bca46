# Read-only site check. SELECT statements only; writes site_report.json next to this script.
# Keep this file ASCII (Windows PowerShell 5.1 misreads UTF-8 without BOM).
#
#   powershell -ExecutionPolicy Bypass -File site_check.ps1 -Server . -Database SITEDB -Machine A-0001
#   add  -User sa      for SQL login (password is typed at the prompt and never saved)
#   add  -Sample       to also take the 3 newest raw records per technique (client data: ask first)
param(
    [string]$Server = ".",
    [string]$Database = "SITEDB",
    [string]$Machine = "A-0001",
    [string]$User = "",
    [switch]$Sample
)
$ErrorActionPreference = "Stop"
$report = [ordered]@{ environment = [ordered]@{}; databases = @(); schema = @(); funnel = @(); samples = @(); errors = @() }
$envInfo = $report.environment

function Step($name, $block) {
    try { & $block } catch { $script:report.errors += "$name : $($_.Exception.Message)" }
}

Step "windows" {
    $os = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    $envInfo.windows = "$($os.ProductName) build $($os.CurrentBuild).$($os.UBR) $($os.EditionID)"
    $envInfo.arch = $env:PROCESSOR_ARCHITECTURE
    $envInfo.locale = (Get-Culture).Name
    $envInfo.codepage = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage").ACP
}
Step "odbc" {
    $k = "HKLM:\SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers"
    $envInfo.odbc = ((Get-Item $k).Property | Where-Object { $_ -match "SQL" }) -join "; "
}
Step "dotnet" { $envInfo.dotnet_release = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full").Release }
Step "webview2" {
    $k = "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    $envInfo.webview2 = (Get-ItemProperty $k).pv
}
Step "instances" {
    $k = "HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL"
    $envInfo.sql_instances = (Get-Item $k).Property -join "; "
}

$cn = New-Object System.Data.SqlClient.SqlConnection
if ($User) {
    $pw = Read-Host "SQL password for $User" -AsSecureString
    $pw.MakeReadOnly()
    $cn.ConnectionString = "Server=$Server;Database=$Database;Connect Timeout=10"
    $cn.Credential = New-Object System.Data.SqlClient.SqlCredential($User, $pw)
} else {
    $cn.ConnectionString = "Server=$Server;Database=$Database;Integrated Security=True;Connect Timeout=10"
}

function Query([string]$sql, $machine) {
    $cmd = $cn.CreateCommand()
    $cmd.CommandText = $sql
    $cmd.CommandTimeout = 60
    if ($machine) { [void]$cmd.Parameters.AddWithValue("@m", $machine) }
    $reader = $cmd.ExecuteReader()
    try {
        while ($reader.Read()) {
            $row = [ordered]@{}
            for ($i = 0; $i -lt $reader.FieldCount; $i++) {
                $v = $reader.GetValue($i)
                if ($v -is [DBNull]) { $v = $null }
                elseif ($v -is [byte[]]) { $v = ([BitConverter]::ToString($v)).Replace("-", "") }
                elseif ($v -is [DateTime]) { $v = $v.ToString("yyyy-MM-dd HH:mm:ss") }
                $row[$reader.GetName($i)] = $v
            }
            [pscustomobject]$row
        }
    } finally { $reader.Close() }
}

$mine = "(SELECT MpIntno FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = @m)"

Step "connect" {
    $cn.Open()
    # Do not block the plant's own writes while we read.
    $c = $cn.CreateCommand(); $c.CommandText = "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED"; [void]$c.ExecuteNonQuery()
}
if ($cn.State -eq "Open") {
    Step "server" {
        $s = Query "SELECT CONVERT(nvarchar(64), SERVERPROPERTY('ProductVersion')) AS ver, CONVERT(nvarchar(128), SERVERPROPERTY('Edition')) AS edition, CONVERT(nvarchar(128), SERVERPROPERTY('Collation')) AS collation, CONVERT(int, SERVERPROPERTY('IsIntegratedSecurityOnly')) AS windows_auth_only"
        $envInfo.sql_version = $s.ver
        $envInfo.sql_edition = $s.edition
        $envInfo.sql_collation = $s.collation
        $envInfo.sql_windows_auth_only = $s.windows_auth_only
        $envInfo.server = $Server
        $envInfo.database = $Database
        $envInfo.machine = $Machine
    }
    Step "databases" { $report.databases = @(Query "SELECT name, compatibility_level, collation_name FROM sys.databases WHERE database_id > 4 ORDER BY name") }
    Step "schema" { $report.schema = @(Query "SELECT TABLE_NAME AS t, COLUMN_NAME AS c, DATA_TYPE AS type, CHARACTER_MAXIMUM_LENGTH AS len, IS_NULLABLE AS nullable FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME IN ('COMPREG','MPKT','MPKT_TECH','measva') ORDER BY TABLE_NAME, ORDINAL_POSITION") }
    Step "table_rows" { $report.table_rows = @(Query "SELECT OBJECT_NAME(object_id) AS t, SUM(rows) AS n FROM sys.partitions WHERE index_id IN (0,1) AND OBJECT_NAME(object_id) IN ('COMPREG','MPKT','MPKT_TECH','measva') GROUP BY object_id") }
    Step "points" { $report.points = @(Query "SELECT COUNT(*) AS n FROM MPKT WHERE REPLACE(MpCompno, ' ', '') = @m" $Machine)[0].n }
    Step "funnel" {
        $report.funnel = @(Query "SELECT m.AssignmentInt AS assignment, t.TechName AS tech_name, COUNT(*) AS records, SUM(CASE WHEN m.SymCache IS NULL THEN 1 ELSE 0 END) AS symcache_null, MIN(DATALENGTH(m.SymCache)) AS len_min, MAX(DATALENGTH(m.SymCache)) AS len_max, MIN(m.DateTime) AS first_at, MAX(m.DateTime) AS last_at FROM measva m LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt WHERE m.MpktInt IN $mine GROUP BY m.AssignmentInt, t.TechName ORDER BY m.AssignmentInt" $Machine)
    }
    if ($Sample) {
        Step "samples" {
            $report.samples = @(Query "SELECT * FROM (SELECT m.AssignmentInt AS assignment, t.TechName AS tech_name, p.MpNumber AS point_no, m.DateTime AS measured_at, m.SymCache AS symcache, ROW_NUMBER() OVER (PARTITION BY m.AssignmentInt, t.TechName ORDER BY m.DateTime DESC) AS rn FROM measva m JOIN MPKT p ON p.MpIntno = m.MpktInt LEFT JOIN MPKT_TECH t ON t.MpktInt = m.MpktInt AND t.AssInt = m.AssignmentInt WHERE m.MpktInt IN $mine) x WHERE rn <= 3" $Machine)
        }
    }
    $cn.Close()
}

$out = Join-Path $PSScriptRoot "site_report.json"
[IO.File]::WriteAllText($out, (ConvertTo-Json $report -Depth 4), (New-Object Text.UTF8Encoding($false)))
Write-Host "Saved $out"
Write-Host "Errors: $($report.errors.Count)"
$report.errors | ForEach-Object { Write-Host "  $_" }
$report.funnel | Format-Table assignment, tech_name, records, len_min, len_max -AutoSize | Out-String | Write-Host
