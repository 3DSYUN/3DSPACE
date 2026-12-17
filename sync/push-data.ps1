#Requires -Version 5.1
<#
.SYNOPSIS
  把本机数据库推送到服务器，替换线上数据（带停服保护、自动备份和一键回滚）。
.DESCRIPTION
  SQLite 同一时刻只能有一个写入进程，所以不能“双向实时同步”。本脚本采用安全的一次性切换：
    1) 在本机做一致性快照（不中断本机工作台）；
    2) 上传到服务器 /tmp；
    3) 在服务器上停服 -> 备份旧库 -> 恢复新库到空目录并校验 -> 原子切换 -> 启动 -> 健康检查；
       服务起不来会自动回滚到切换前的数据。
  旧的数据库目录和切换前的备份都会保留，确认无误后可手动删除。
.EXAMPLE
  .\sync\push-data.ps1
  .\sync\push-data.ps1 -Database D:\something\workbench.sqlite3
  .\sync\push-data.ps1 -Sudo -Server ubuntu@1.2.3.4 -Force
#>
[CmdletBinding()]
param(
  [switch]$Sudo,
  [switch]$Force,
  [string]$Server,
  [string]$Database
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'sync.config.ps1')
if (-not $Server) { $Server = $SyncServer }
if (-not $Database) { $Database = Join-Path $SyncLocalDataDir 'workbench.sqlite3' }
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

if (-not (Test-Path -LiteralPath $Database)) {
  throw "找不到本机数据库：$Database（可在本机工作台里操作一次后再试，或用 -Database 指定路径）"
}

if (-not $Force) {
  Write-Host '即将用【本机】数据库替换【服务器】上的线上数据：' -ForegroundColor Yellow
  Write-Host "  本机：  $Database"
  Write-Host "  服务器：$Server  ($SyncDataDir)"
  Write-Host '  服务器会先停服并自动备份旧库，失败可回滚。'
  $ans = Read-Host '输入 yes 继续'
  if ($ans -ne 'yes') { Write-Host '已取消。'; return }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stage = Join-Path $env:TEMP "push-$stamp.sqlite3"

Write-Host '=== 1/3 在本机做一致性快照（不停止本机服务）===' -ForegroundColor Cyan
if (Test-Path -LiteralPath $stage) { Remove-Item $stage -Force }
Push-Location $SyncProjectDir
try { python maintenance.py backup $stage --source $Database } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw '本机备份失败' }

$remoteFile = "/tmp/push-$stamp.sqlite3"
Write-Host "=== 2/3 上传到 $Server：$remoteFile ===" -ForegroundColor Cyan
scp $stage "${Server}:$remoteFile"
if ($LASTEXITCODE -ne 0) { throw '上传失败，请先确认 SSH 可用' }
Remove-Item $stage -Force

Write-Host '=== 3/3 在服务器上应用（停服 -> 备份 -> 恢复 -> 切换 -> 健康检查）===' -ForegroundColor Cyan
$prefix = if ($Sudo) { 'sudo ' } else { '' }
$template = @'
set -e
__PREFIX__bash "__APPDIR__/deploy/apply-restore.sh" "__REMOTEFILE__"
'@
$remote = $template.Replace('__PREFIX__', $prefix).Replace('__APPDIR__', $SyncAppDir).
                     Replace('__REMOTEFILE__', $remoteFile)
$remote | ssh $Server "bash -s"
if ($LASTEXITCODE -ne 0) { throw '服务器应用失败（已在服务器上回滚，请看上面的输出）' }

Write-Host '完成：服务器已使用本机数据，旧库保留可回滚。' -ForegroundColor Green
