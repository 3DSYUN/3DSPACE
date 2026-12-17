#!/usr/bin/env bash
# 用本机同步过来的数据库替换**已有**的线上数据目录。
#
# 流程：停服 -> 备份旧库 -> 把新库恢复到空目录并校验 -> 原子切换目录 -> 启动 -> 健康检查；
#       任一步失败都会保留现场，服务启动失败则自动回滚到切换前的数据。
#
# 使用方法（由 sync/push-data.ps1 自动调用，也可手动执行）：
#   sudo bash /opt/showroom/deploy/apply-restore.sh /tmp/push-20261217-120000.sqlite3
#
# 注意：首次部署、数据目录还空着时请改用 deploy/install.sh --restore，不要用本脚本。
set -euo pipefail

ENV_FILE=${ENV_FILE:-/etc/showroom/showroom.env}
# shellcheck disable=SC1090
if [ -r "$ENV_FILE" ]; then . "$ENV_FILE"; fi

APP_DIR=${SHOWROOM_APP_DIR:-/opt/showroom}
DATA_DIR=${SHOWROOM_DATA_DIR:-/var/lib/showroom}
BACKUP_DIR=${SHOWROOM_BACKUP_DIR:-/var/backups/showroom}
PORT=${SHOWROOM_PORT:-8092}
ORIGIN=${SHOWROOM_ORIGIN:-}
PYTHON="$APP_DIR/venv/bin/python"
RUN_USER=${SHOWROOM_RUN_USER:-showroom}
SERVICE=showroom

SRC=${1:-}
[ -n "$SRC" ] || { echo "用法：sudo bash $0 <已上传的 .sqlite3 文件>"; exit 1; }
[ -f "$SRC" ] || { echo "找不到文件：$SRC"; exit 1; }
[ "$(id -u)" -eq 0 ] || { echo "请用 root 运行：sudo bash $0 $SRC"; exit 1; }
[ -x "$PYTHON" ] || { echo "找不到 $PYTHON，请先运行 deploy/install.sh"; exit 1; }
systemctl cat "$SERVICE" >/dev/null 2>&1 || { echo "服务 $SERVICE 未安装，请先运行 deploy/install.sh"; exit 1; }
if [ -z "$(ls -A "$DATA_DIR" 2>/dev/null)" ]; then
  echo "数据目录 $DATA_DIR 为空：首次部署请用 deploy/install.sh --restore，本脚本用于替换已有数据。"
  exit 1
fi

STAMP=$(date +%Y%m%d-%H%M%S)
NEW="$DATA_DIR.new-$STAMP"
OLD="$DATA_DIR.old-$STAMP"
as_user() { runuser -u "$RUN_USER" -- "$@"; }

echo "== 1/6 停止服务 =="
systemctl stop "$SERVICE" || true

echo "== 2/6 备份服务器当前数据库 =="
mkdir -p "$BACKUP_DIR"
chown "$RUN_USER:$RUN_USER" "$BACKUP_DIR" 2>/dev/null || true
as_user "$PYTHON" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" backup "$BACKUP_DIR/pre-sync-$STAMP.sqlite3"

echo "== 3/6 把新库恢复到空目录 =="
chown "$RUN_USER:$RUN_USER" "$SRC"
chmod 600 "$SRC"
as_user "$PYTHON" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" restore "$SRC" "$NEW"
chmod 600 "$NEW/workbench.sqlite3"

echo "== 4/6 校验新库 =="
as_user "$PYTHON" "$APP_DIR/maintenance.py" --data-dir "$NEW" check --database "$NEW/workbench.sqlite3"

echo "== 5/6 原子切换数据目录 =="
mv "$DATA_DIR" "$OLD"
mv "$NEW" "$DATA_DIR"
chown -R "$RUN_USER:$RUN_USER" "$DATA_DIR"

echo "== 6/6 启动服务并健康检查 =="
systemctl start "$SERVICE"
sleep 2
if systemctl is-active --quiet "$SERVICE"; then
  host=$(printf '%s' "${ORIGIN#*://}" | cut -d/ -f1)
  curl -fsS -o /dev/null -w "健康检查 HTTP %{http_code}\n" \
       -H "Host: ${host:-127.0.0.1:$PORT}" "http://127.0.0.1:$PORT/health" \
    || echo "健康检查未通过，请查看：journalctl -u $SERVICE -n 50"
  rm -f "$SRC"
  echo
  echo "同步完成。"
  echo "  切换前的备份：$BACKUP_DIR/pre-sync-$STAMP.sqlite3"
  echo "  旧数据目录：  $OLD"
  echo "  确认一切正常后可释放空间：rm -rf $OLD"
else
  echo "服务启动失败，正在回滚到切换前的数据……"
  systemctl stop "$SERVICE" || true
  rm -rf "$DATA_DIR"
  mv "$OLD" "$DATA_DIR"
  chown -R "$RUN_USER:$RUN_USER" "$DATA_DIR"
  systemctl start "$SERVICE" || true
  echo "已回滚。请查看：journalctl -u $SERVICE -n 50"
  exit 1
fi
