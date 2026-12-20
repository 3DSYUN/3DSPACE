# ============================================================
# 同步配置：改这里即可，sync/ 下的三个脚本都读取本文件
#   sync-code.ps1  本机程序  -> 服务器（tar + scp，可选重新安装）
#   pull-data.ps1  服务器数据 -> 本机（下载最新备份）
#   push-data.ps1  本机数据  -> 服务器（停服、备份、切换、可回滚）
# 也可用环境变量临时覆盖：SHOWROOM_SERVER / SHOWROOM_ORIGIN / SHOWROOM_BASE_DOMAIN
# ============================================================

# SSH 目标：'用户名@主机'，也可以填 ~/.ssh/config 里的别名（例如 'showroom'）
$SyncServer = if ($env:SHOWROOM_SERVER) { $env:SHOWROOM_SERVER } else { 'root@154.219.115.100' }

# 服务器上的路径（必须与 /etc/showroom/showroom.env 一致）
$SyncAppDir    = '/opt/showroom'
$SyncDataDir   = '/var/lib/showroom'
$SyncBackupDir = '/var/backups/showroom'

# 程序对外访问地址（重新安装 / 写入配置时使用）。线上已启用 HTTPS，务必用 https://：
# 程序按这个地址判断「请求来源」，不一致会 403；设成 https 才会下发 Secure Cookie 与 HSTS。
$SyncOrigin = if ($env:SHOWROOM_ORIGIN) { $env:SHOWROOM_ORIGIN } else { 'https://www.3ds.yun' }

# 根域（企业二级域名 + 素材市场市场子域）：market.<根域> = 素材市场，<企业简称>.<根域> = 企业独立站。
# 留空即关闭多域名；需要 *.根域 的 DNS 解析与通配符证书。
$SyncBaseDomain = if ($env:SHOWROOM_BASE_DOMAIN) { $env:SHOWROOM_BASE_DOMAIN } else { '3ds.yun' }

# 本机保存服务器备份的目录
$SyncLocalBackups = Join-Path $env:USERPROFILE 'ShowroomBackups'

# 本机数据库目录（默认 %LOCALAPPDATA%\ShowroomV2，与 workbench.py 一致）
$SyncLocalDataDir = if ($env:SHOWROOM_DATA_DIR) { $env:SHOWROOM_DATA_DIR } else { Join-Path $env:LOCALAPPDATA 'ShowroomV2' }

# 本机项目根目录（自动取 sync/ 的上一级）
$SyncProjectDir = Split-Path -Parent $PSScriptRoot
