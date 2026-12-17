#!/usr/bin/env bash
# 一键安装：把本项目部署到 Ubuntu / Debian 云服务器（systemd 守护 + 反向代理）。
#
# 会自动识别宝塔面板：
#   有宝塔 → 不安装、不改动系统 Nginx（80/443 归宝塔管），只装程序，最后提示在面板里配反向代理；
#   没宝塔 → 安装 Nginx 并写好反向代理配置。
#
# 用法：
#   sudo bash deploy/install.sh --origin http://3d.savewater.net.cn --restore /tmp/showroom-backup.sqlite3
#   sudo bash deploy/install.sh --origin http://203.0.113.10            # 全新开始
#   sudo bash deploy/install.sh --origin https://showroom.example.com  # 已有证书时直接用 https
#
# 重复执行是安全的：会更新程序、保留数据目录；带 --restore 时数据目录必须为空。
set -euo pipefail

APP_DIR=/opt/showroom
DATA_DIR=/var/lib/showroom
BACKUP_DIR=/var/backups/showroom
ENV_FILE=/etc/showroom/showroom.env
BACKEND_PORT=8092
LISTEN_PORT=80
ORIGIN=""
RESTORE=""
PANEL_MODE=auto
PIP_INDEX=""
CONFIG_FILE=""
BASE_DOMAIN=""

usage() {
  cat <<'EOF'
用法：sudo bash deploy/install.sh --origin <对外访问地址> [选项]

  --origin <地址>       必填。浏览器里打开的地址，例如 http://3d.savewater.net.cn 或 https://你的域名
  --restore <文件>      可选。把本机备份的 .sqlite3 恢复到数据目录（数据目录必须为空）
  --no-nginx            服务器用宝塔/其他面板管理网站时：不安装也不配置系统 Nginx
  --with-nginx          即使检测到宝塔也强制安装系统 Nginx（一般不需要）
  --listen <端口>       没有面板时 Nginx 的对外端口，默认 80
  --pip-index <地址>    安装 Python 依赖用的镜像，例如 https://pypi.tuna.tsinghua.edu.cn/simple
  --config <文件>       可选。安装单一配置文件到 /etc/showroom/showroom.ini（域名/端口/品牌）
  --base-domain <根域>  可选。开启企业二级域名，例如 abc.com（需 *.abc.com 解析与通配符证书）
  --app-dir <目录>      程序目录，默认 /opt/showroom
  --data-dir <目录>     数据目录，默认 /var/lib/showroom
  --backup-dir <目录>   备份目录，默认 /var/backups/showroom
  -h, --help            显示本帮助
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --origin) ORIGIN="${2:-}"; shift 2 ;;
    --listen) LISTEN_PORT="${2:-}"; shift 2 ;;
    --restore) RESTORE="${2:-}"; shift 2 ;;
    --pip-index) PIP_INDEX="${2:-}"; shift 2 ;;
    --config) CONFIG_FILE="${2:-}"; shift 2 ;;
    --base-domain) BASE_DOMAIN="${2:-}"; shift 2 ;;
    --app-dir) APP_DIR="${2:-}"; shift 2 ;;
    --data-dir) DATA_DIR="${2:-}"; shift 2 ;;
    --backup-dir) BACKUP_DIR="${2:-}"; shift 2 ;;
    --no-nginx) PANEL_MODE=panel; shift ;;
    --with-nginx) PANEL_MODE=nginx; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1"; usage; exit 1 ;;
  esac
done

[ -n "$ORIGIN" ] || { echo "缺少必填参数 --origin"; usage; exit 1; }
case "$ORIGIN" in
  http://*|https://*) ;;
  *) echo "--origin 必须以 http:// 或 https:// 开头：$ORIGIN"; exit 1 ;;
esac
case "${ORIGIN#*://}" in
  */*|*\?*|*@*|*" "*) echo "--origin 不能包含路径、参数、空格或账号：$ORIGIN"; exit 1 ;;
esac
[[ "$LISTEN_PORT" =~ ^[0-9]+$ ]] && [ "$LISTEN_PORT" -ge 1 ] && [ "$LISTEN_PORT" -le 65535 ] || {
  echo "--listen 必须是 1–65535 的端口：$LISTEN_PORT"; exit 1; }
[ "$(id -u)" -eq 0 ] || { echo "请用 root 运行：sudo bash $0 --origin $ORIGIN ..."; exit 1; }
command -v apt-get >/dev/null 2>&1 || { echo "本脚本只支持 Ubuntu / Debian（需要 apt-get）。"; exit 1; }

PANEL=0
case "$PANEL_MODE" in
  auto) if [ -d /www/server/panel ]; then PANEL=1; fi ;;
  panel) PANEL=1 ;;
  nginx) PANEL=0 ;;
esac

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
as_showroom() { runuser -u showroom -- "$@"; }
step() { echo; echo "=== $* ==="; }

origin_host() {
  "$PY" - "$1" <<'PY'
import sys
from urllib.parse import urlsplit
host = urlsplit(sys.argv[1]).hostname or ""
print("_" if (not host or host.replace(".", "").isdigit() or ":" in host) else host)
PY
}

step "1/9 安装系统依赖"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
if [ "$PANEL" -eq 1 ]; then
  apt-get install -y python3 python3-venv python3-pip rsync curl
  echo "检测到宝塔面板：不安装系统 Nginx，80/443 端口继续由宝塔管理。"
else
  apt-get install -y python3 python3-venv python3-pip nginx rsync curl
fi

PY=""
# Prefer the newest interpreter; 3.10 is enough for this codebase.
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY="$candidate"; break
  fi
done
[ -n "$PY" ] || {
  echo "需要 Python 3.10 或更高版本（当前系统自带：$(python3 -V 2>&1)）。"
  echo "Ubuntu 22.04 可执行：sudo add-apt-repository -y ppa:deadsnakes/ppa && sudo apt update && sudo apt install -y python3.11 python3.11-venv"
  echo "然后重新运行本脚本（会自动选用 python3.11）。"
  exit 1; }
echo "使用 $PY ($("$PY" -V 2>&1))"

step "2/9 创建服务账号与目录"
if ! id -u showroom >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin showroom
fi
install -d -m 755 "$APP_DIR"
install -d -o showroom -g showroom -m 750 "$DATA_DIR"
install -d -o showroom -g showroom -m 750 "$BACKUP_DIR"
install -d -m 750 /etc/showroom

step "3/9 复制程序到 $APP_DIR"
if [ "$SRC_DIR" != "$APP_DIR" ]; then
  rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' --exclude '.git' --exclude '/venv' \
        --exclude '/config/showroom.ini' \
        "$SRC_DIR"/ "$APP_DIR"/
fi
chown -R root:root "$APP_DIR"
chmod -R a+rX "$APP_DIR"
# 从 Windows 打包上传的文件没有执行位；systemd 直接执行 backup.sh，必须补上。
chmod 755 "$APP_DIR/deploy/install.sh" "$APP_DIR/deploy/backup.sh" "$APP_DIR/deploy/set-origin.sh" "$APP_DIR/deploy/apply-restore.sh"

step "4/9 创建 Python 虚拟环境并安装依赖"
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
  "$PY" -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install --upgrade pip >/dev/null
if [ -n "$PIP_INDEX" ]; then
  "$APP_DIR/venv/bin/pip" install -i "$PIP_INDEX" -r "$APP_DIR/requirements.txt"
else
  "$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"
fi
chown -R root:root "$APP_DIR/venv"

step "5/9 写入配置 $ENV_FILE"
# 可选的单一配置文件：域名/端口/品牌都放在一个文件里，环境变量仍可覆盖其中各项。
CONFIG_LINE=""
if [ -n "$CONFIG_FILE" ]; then
  [ -f "$CONFIG_FILE" ] || { echo "找不到配置文件：$CONFIG_FILE"; exit 1; }
  install -m 640 -o root -g showroom "$CONFIG_FILE" /etc/showroom/showroom.ini
  CONFIG_LINE="SHOWROOM_CONFIG=/etc/showroom/showroom.ini"
  echo "已安装单一配置文件：/etc/showroom/showroom.ini"
fi
cat > "$ENV_FILE" <<EOF
# 由 deploy/install.sh 生成；修改后执行 sudo systemctl restart showroom
SHOWROOM_DATA_DIR=$DATA_DIR
SHOWROOM_HOST=127.0.0.1
SHOWROOM_PORT=$BACKEND_PORT
SHOWROOM_ORIGIN=$ORIGIN
SHOWROOM_NO_BROWSER=1
SHOWROOM_BACKUP_DIR=$BACKUP_DIR
SHOWROOM_BACKUP_KEEP_DAYS=14
$CONFIG_LINE
EOF
if [ -n "$BASE_DOMAIN" ]; then
  echo "SHOWROOM_BASE_DOMAIN=$BASE_DOMAIN" >> "$ENV_FILE"
  echo "已开启企业二级域名，根域：$BASE_DOMAIN（记得解析 *.${BASE_DOMAIN} 并申请通配符证书）"
fi
# 属主 root、属组 showroom：服务账号和备份任务都能读到配置，其他系统用户读不到。
chown root:showroom "$ENV_FILE"
chmod 640 "$ENV_FILE"

step "6/9 检查运行资源"
as_showroom "$APP_DIR/venv/bin/python" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" check

step "7/9 恢复备份数据"
if [ -n "$RESTORE" ]; then
  [ -f "$RESTORE" ] || { echo "找不到备份文件：$RESTORE"; exit 1; }
  systemctl stop showroom 2>/dev/null || true
  if [ -n "$(ls -A "$DATA_DIR" 2>/dev/null)" ]; then
    echo "数据目录 $DATA_DIR 非空，拒绝恢复，以免覆盖现有数据。"
    echo "如确实要换成这份备份，请先手动清空 $DATA_DIR 再重试。"
    exit 1
  fi
  chown showroom:showroom "$RESTORE"
  chmod 600 "$RESTORE"
  as_showroom "$APP_DIR/venv/bin/python" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" \
              restore "$RESTORE" "$DATA_DIR"
  # 恢复是在普通 shell 里做的，不会继承服务的 UMask=0077；数据库含密码哈希，这里收紧权限。
  chmod 600 "$DATA_DIR/workbench.sqlite3"
  as_showroom "$APP_DIR/venv/bin/python" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" \
              check --database "$DATA_DIR/workbench.sqlite3"
  echo "备份已恢复并通过校验。原始备份文件含密码哈希，请尽快从服务器删除：$RESTORE"
else
  echo "未指定 --restore，保留现有数据目录内容。"
fi

step "8/9 安装 systemd 服务与自动备份"
sed -e "s#/opt/showroom#$APP_DIR#g" -e "s#/var/lib/showroom#$DATA_DIR#g" \
    -e "s#/etc/showroom/showroom.env#$ENV_FILE#g" \
    "$SRC_DIR/deploy/showroom.service" > /etc/systemd/system/showroom.service
sed -e "s#/opt/showroom#$APP_DIR#g" -e "s#/var/backups/showroom#$BACKUP_DIR#g" \
    "$SRC_DIR/deploy/showroom-backup.service" > /etc/systemd/system/showroom-backup.service
cp "$SRC_DIR/deploy/showroom-backup.timer" /etc/systemd/system/showroom-backup.timer
systemctl daemon-reload
systemctl enable showroom
systemctl enable --now showroom-backup.timer
systemctl restart showroom
sleep 2
systemctl --no-pager --lines=8 status showroom || true

HOST_ONLY="$(origin_host "$ORIGIN")"

if [ "$PANEL" -eq 1 ]; then
  step "9/9 宝塔面板：反向代理与证书在面板里配置"
  cat <<EOF
程序已装好并启动，只监听本机 127.0.0.1:$BACKEND_PORT。
接下来在宝塔面板里做（详细步骤见《部署到云服务器.md》第六、七节）：

  1. 网站 → $HOST_ONLY → 设置 → 配置文件
     · 在 server { } 里加一行：client_max_body_size 80m;
     · 在宝塔自带的  location ~ .*\\.(gif|jpg|jpeg|png|bmp|swf)\$  这一行【之前】，
       粘贴 $APP_DIR/deploy/bt-nginx.conf 的全部内容
     · 保存 → 重载配置
  2. 浏览器打开 $ORIGIN ，确认能登录
  3. 网站 → $HOST_ONLY → SSL → Let's Encrypt → 申请证书 → 开启「强制 HTTPS」
  4. 切换程序对外地址并重启：
     sudo bash $APP_DIR/deploy/set-origin.sh https://$HOST_ONLY

EOF
else
  step "9/9 配置 Nginx 并启动"
  SERVER_NAME="_"
  if [ "$HOST_ONLY" != "_" ]; then SERVER_NAME="$HOST_ONLY _"; fi
  sed -e "s#listen 80 default_server;#listen $LISTEN_PORT default_server;#g" \
      -e "s#listen \[::\]:80 default_server;#listen [::]:$LISTEN_PORT default_server;#g" \
      -e "s#server_name _;#server_name $SERVER_NAME;#g" \
      -e "s#127.0.0.1:8092#127.0.0.1:$BACKEND_PORT#g" \
      "$SRC_DIR/deploy/nginx-showroom.conf" > /etc/nginx/sites-available/showroom
  rm -f /etc/nginx/sites-enabled/default
  ln -sfn /etc/nginx/sites-available/showroom /etc/nginx/sites-enabled/showroom
  nginx -t
  systemctl enable --now nginx
  systemctl reload nginx
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | head -1 | grep -q "active"; then
    ufw allow "$LISTEN_PORT/tcp"
  fi

  cat <<EOF

部署完成。

  访问地址： $ORIGIN
  程序目录： $APP_DIR
  数据目录： $DATA_DIR
  备份目录： $BACKUP_DIR（每天 03:30 左右自动备份，保留 14 天）

接下来：
  1. 在云厂商控制台的「防火墙 / 安全组」里放行 TCP $LISTEN_PORT（以及 SSH 的 22）。
  2. 浏览器打开 $ORIGIN ，用平台管理员账号登录。
EOF
  if [ "$HOST_ONLY" != "_" ]; then
    cat <<EOF
  3. 还没有 HTTPS（现在是 http://）的话，签好证书后执行：
     sudo bash $APP_DIR/deploy/set-origin.sh https://$HOST_ONLY
EOF
  else
    cat <<EOF
  3. 当前是明文 HTTP（无域名）。有域名并签好证书后，用下面的命令切到 HTTPS：
     sudo bash $APP_DIR/deploy/set-origin.sh https://你的域名
EOF
  fi
fi

if [ -z "$RESTORE" ]; then
  cat <<EOF

还没有平台管理员（全新部署）时执行：
  sudo -u showroom $APP_DIR/venv/bin/python $APP_DIR/maintenance.py --data-dir $DATA_DIR create-platform-admin 登录名
EOF
fi
cat <<EOF

查看日志：sudo journalctl -u showroom -f
EOF
