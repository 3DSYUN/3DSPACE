#Requires -Version 5.1
<#
.SYNOPSIS
  从服务器下载一份最新的数据备份到本机（只读，安全）。
.DESCRIPTION
  先让服务器执行 deploy/backup.sh 生成一份 SQLite 一致性快照（不会中断线上服务），
  再把最新的一份下载到本机备份目录，最后在本机做一次数据库校验。
  这是“服务器 -> 本机”的同步方向，任何时候都可以安全执行。
.EXAMPLE
  .\sync\pull-data.ps1
  .\sync\pull-data.ps1 -Server root@154.219.115.100 -Destination D:\ShowroomBackups
#>
[CmdletBinding()]
param(
  [switch]$Sudo,
  [string]$Server,
  [string]$Destination
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'sync.config.ps1')
if (-not $Server) { $Server = $SyncServer }
if (-not $Destination) { $Destination = $SyncLocalBackups }
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

New-Item -ItemType Directory -Force $Destination | Out-Null

Write-Host '=== 1/3 让服务器生成一份最新备份 ===' -ForegroundColor Cyan
$prefix = if ($Sudo) { 'sudo ' } else { '' }
$template = @'
set -e
ENV_FILE=/etc/showroom/showroom.env
[ -r "$ENV_FILE" ] && . "$ENV_FILE"
APP_DIR=${SHOWROOM_APP_DIR:-__APPDIR__}
BACKUP_DIR=${SHOWROOM_BACKUP_DIR:-__BACKUPDIR__}
__PREFIX__bash "$APP_DIR/deploy/backup.sh" >/dev/null
newest=$(ls -1t "$BACKUP_DIR"/showroom-*.sqlite3 | head -1)
printf 'SHOWROOM_NEWEST=%s\n' "$newest"
'@
$remote = $template.Replace('__APPDIR__', $SyncAppDir).Replace('__BACKUPDIR__', $SyncBackupDir).
                     Replace('__PREFIX__', $prefix)

$out = $remote | ssh $Server "bash -s"
if ($LASTEXITCODE -ne 0) { throw '服务器生成备份失败，请先确认 SSH 可用：ssh $Server' }
$out | ForEach-Object { Write-Host "  $_" }

$line = $out | Where-Object { $_ -like 'SHOWROOM_NEWEST=*' } | Select-Object -Last 1
if (-not $line) { throw '没有从服务器取到备份路径' }
$remotePath = $line.Substring('SHOWROOM_NEWEST='.Length).Trim()
$leaf = Split-Path -Leaf $remotePath
$local = Join-Path $Destination $leaf

Write-Host "=== 2/3 下载 $remotePath ===" -ForegroundColor Cyan
scp "${Server}:$remotePath" $local
if ($LASTEXITCODE -ne 0) { throw '下载失败' }
Write-Host ("已保存：{0}（{1} MB）" -f $local, [math]::Round((Get-Item $local).Length / 1MB, 2))

Write-Host '=== 3/3 本机校验 ===' -ForegroundColor Cyan
Push-Location $SyncProjectDir
try { python maintenance.py check --database $local } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw '本机校验未通过，文件可能不完整' }

Write-Host '完成：服务器数据已拉取到本机。' -ForegroundColor Green
