# ============================================================
# 同步配置：改这里即可，sync/ 下的三个脚本都读取本文件
#   sync-code.ps1  本机程序  -> 服务器（tar + scp，可选重新安装）
#   pull-data.ps1  服务器数据 -> 本机（下载最新备份）
#   push-data.ps1  本机数据  -> 服务器（停服、备份、切换、可回滚）
# 也可用环境变量临时覆盖：SHOWROOM_SERVER / SHOWROOM_ORIGIN
# ============================================================

# SSH 目标：'用户名@主机'，也可以填 ~/.ssh/config 里的别名（例如 'showroom'）
$SyncServer = if ($env:SHOWROOM_SERVER) { $env:SHOWROOM_SERVER } else { 'root@154.219.115.100' }

# 服务器上的路径（必须与 /etc/showroom/showroom.env 一致）
$SyncAppDir    = '/opt/showroom'
$SyncDataDir   = '/var/lib/showroom'
$SyncBackupDir = '/var/backups/showroom'

# 程序对外访问地址（重新安装 / 写入配置时使用）
$SyncOrigin = if ($env:SHOWROOM_ORIGIN) { $env:SHOWROOM_ORIGIN } else { 'https://3d.savewater.net.cn' }

# 本机保存服务器备份的目录
$SyncLocalBackups = Join-Path $env:USERPROFILE 'ShowroomBackups'

# 本机数据库目录（默认 %LOCALAPPDATA%\ShowroomV2，与 workbench.py 一致）
$SyncLocalDataDir = if ($env:SHOWROOM_DATA_DIR) { $env:SHOWROOM_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'ShowroomV2' }

# 本机项目根目录（自动取 sync/ 的上一级）
$SyncProjectDir = Split-Path -Parent $PSScriptRoot
