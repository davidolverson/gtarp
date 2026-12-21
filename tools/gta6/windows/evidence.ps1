# Capture lab6 evidence into a log file: listeners, token levels, MariaDB bind/version/grants and a readback.
# Usage: powershell -File evidence.ps1 -Lab <lab dir> -Out <file> [-Sql "<readback query>"] [-Label <text>]
# <lab dir> must hold secrets\root.cnf and secrets\lab6.cnf (client option files, never printed) and mariadb\*\bin.
param([Parameter(Mandatory)][string]$Lab,[Parameter(Mandatory)][string]$Out,[string]$Sql='',[string]$Label='')
$ErrorActionPreference='Continue'
$mysql=(Get-ChildItem "$Lab\mariadb\*\bin\mariadb.exe" | Select-Object -First 1).FullName
$lines=New-Object System.Collections.Generic.List[string]
function Add-Line($t){ $lines.Add([string]$t) }
Add-Line "# lab6 evidence $Label $((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))"
$procs=@(Get-Process vimp-server,mariadbd -ErrorAction SilentlyContinue)
# vimp_js 1 runs resource JS (oxmysql) in a node.exe child of vimp-server: it holds the DB connection.
foreach($v in @(Get-Process vimp-server -ErrorAction SilentlyContinue)){
  $procs+=@(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($v.Id)" | ForEach-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue })
}
foreach($p in $procs){
  Add-Line ("## " + (& "$PSScriptRoot\tokinfo.ps1" -Pids $p.Id))
  foreach($c in Get-NetTCPConnection -OwningProcess $p.Id -State Listen -ErrorAction SilentlyContinue){ Add-Line "TCP LISTEN $($c.LocalAddress):$($c.LocalPort) pid=$($p.Id)" }
  foreach($u in Get-NetUDPEndpoint -OwningProcess $p.Id -ErrorAction SilentlyContinue){ Add-Line "UDP $($u.LocalAddress):$($u.LocalPort) pid=$($p.Id)" }
}
if(-not $procs){ Add-Line 'no vimp-server or mariadbd process running' }
Add-Line '## netstat -ano (lab ports 7788, 33306)'
netstat -ano | Select-String ':7788 |:33306 ' | ForEach-Object { Add-Line $_.Line.Trim() }
Add-Line '## MariaDB (root option file, values only)'
& $mysql "--defaults-file=$Lab\secrets\root.cnf" -N -e "SELECT CONCAT('version=',VERSION(),' bind_address=',@@bind_address,' port=',@@port,' skip_networking=',@@skip_networking); SELECT CONCAT('account ',user,'@',host) FROM mysql.user WHERE user='lab6';" 2>&1 | ForEach-Object { Add-Line $_ }
& $mysql "--defaults-file=$Lab\secrets\root.cnf" -N -e "SHOW GRANTS FOR 'lab6'@'127.0.0.1'" 2>&1 | ForEach-Object { Add-Line ($_ -replace "PASSWORD '[^']*'","PASSWORD 'REDACTED'") }
if($Sql){
  Add-Line "## readback as lab6: $Sql"
  & $mysql "--defaults-file=$Lab\secrets\lab6.cnf" -e $Sql 2>&1 | ForEach-Object { Add-Line $_ }
}
$lines | Set-Content -Encoding utf8 $Out
