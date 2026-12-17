#!/usr/bin/env bash
# 每日备份：使用 SQLite 在线一致性快照，校验通过后才落盘，并清理过期备份。
# 由 systemd 定时器 showroom-backup.timer 触发，也可以手动执行：sudo systemctl start showroom-backup.service
set -euo pipefail

ENV_FILE=${ENV_FILE:-/etc/showroom/showroom.env}
if [ -r "$ENV_FILE" ]; then
  . "$ENV_FILE"
fi

APP_DIR=${SHOWROOM_APP_DIR:-/opt/showroom}
DATA_DIR=${SHOWROOM_DATA_DIR:-/var/lib/showroom}
BACKUP_DIR=${SHOWROOM_BACKUP_DIR:-/var/backups/showroom}
KEEP_DAYS=${SHOWROOM_BACKUP_KEEP_DAYS:-14}
PYTHON="$APP_DIR/venv/bin/python"

mkdir -p "$BACKUP_DIR"
stamp=$(date +%Y%m%d-%H%M%S)
"$PYTHON" "$APP_DIR/maintenance.py" --data-dir "$DATA_DIR" backup "$BACKUP_DIR/showroom-$stamp.sqlite3"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'showroom-*.sqlite3' -mtime +"$KEEP_DAYS" -print -delete
echo "备份完成：$BACKUP_DIR/showroom-$stamp.sqlite3"
