#Requires -Version 5.1
<#
.SYNOPSIS
  打包本机项目并通过 tar + scp 上传到 Ubuntu 服务器；可选在服务器上直接安装/更新。
.DESCRIPTION
  与《部署到云服务器.md》一致：排除 .git / __pycache__ / venv / *.pyc / *.sqlite3 /
  打包分卷后生成 tar.gz，scp 到服务器 /tmp。
  带 -Deploy 时，在服务器上执行 deploy/install.sh（幂等，只更新程序，不动数据目录）。
.EXAMPLE
  .\sync\sync-code.ps1
  .\sync\sync-code.ps1 -Deploy
  .\sync\sync-code.ps1 -Deploy -Sudo -Server ubuntu@1.2.3.4
#>
[CmdletBinding()]
param(
  [switch]$Deploy,
  [switch]$Sudo,
  [string]$Server,
  [string]$Origin
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'sync.config.ps1')
if (-not $Server) { $Server = $SyncServer }
if (-not $Origin) { $Origin = $SyncOrigin }
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

$project = (Resolve-Path $SyncProjectDir).Path
$name    = Split-Path -Leaf $project
$parent  = Split-Path -Parent $project
$stamp   = Get-Date -Format 'yyyyMMdd-HHmmss'
$file    = "$name-$stamp.tar.gz"
$tar     = Join-Path $env:TEMP $file

Write-Host "=== 打包 $project ===" -ForegroundColor Cyan
tar -czf $tar `
  --exclude="$name/.git" `
  --exclude="$name/venv" `
  --exclude="$name/config/showroom.ini" `
  --exclude='*__pycache__*' `
  --exclude='*.pyc' `
  --exclude='*.sqlite3' `
  --exclude='*.sqlite3-wal' `
  --exclude='*.sqlite3-shm' `
  --exclude='*_bundle*.txt' `
  -C $parent $name
if ($LASTEXITCODE -ne 0) { throw '打包失败' }

$sizeMB = [math]::Round((Get-Item $tar).Length / 1MB, 2)
Write-Host ("包大小：{0} MB" -f $sizeMB)

Write-Host "=== 上传到 ${Server}:/tmp/ ===" -ForegroundColor Cyan
scp $tar "${Server}:/tmp/$file"
if ($LASTEXITCODE -ne 0) { throw "上传失败，请先确认 SSH 可用：ssh $Server" }
Remove-Item $tar -Force

if (-not $Deploy) {
  Write-Host ''
  Write-Host '已完成打包上传。要在服务器上安装/更新，执行下面这条命令：' -ForegroundColor Yellow
  Write-Host "  ssh $Server ""rm -rf /tmp/$name && tar -xzf /tmp/$file -C /tmp && cd /tmp/$name && bash deploy/install.sh --origin $Origin"""
  return
}

Write-Host '=== 在服务器上安装/更新（数据目录保持不变）===' -ForegroundColor Cyan
$prefix = if ($Sudo) { 'sudo ' } else { '' }
$template = @'
set -e
rm -rf /tmp/__NAME__
tar -xzf /tmp/__FILE__ -C /tmp
cd /tmp/__NAME__
__PREFIX__bash deploy/install.sh --origin "__ORIGIN__"
'@
$remote = $template.Replace('__NAME__', $name).Replace('__FILE__', $file).
                     Replace('__PREFIX__', $prefix).Replace('__ORIGIN__', $Origin)
$remote | ssh $Server "bash -s"
if ($LASTEXITCODE -ne 0) { throw '服务器安装失败，请看上面的报错信息' }

Write-Host '完成：程序已更新，数据目录未改动，服务已重启。' -ForegroundColor Green
