#!/usr/bin/env bash
# 升级脚本：用「当前这份代码」覆盖升级线上实例，**保留数据目录**。
#
# 做的事（都复用已有脚本，不自己造数据操作）：
#   1) 备份：调 deploy/backup.sh（SQLite 在线一致性快照，校验通过才落盘）
#   2) 升级：用同一套参数重跑 deploy/install.sh（不带 --restore，数据目录原样保留）
#   3) 自检：systemd 状态 + 后端 /health + 对外 /health
#
# 用法（在**新代码所在的目录**里执行，install.sh 会把该目录同步到 /opt/showroom）：
#   sudo bash deploy/upgrade.sh                  # 自动读取 /etc/showroom/showroom.env 里的 origin / base_domain
#   sudo bash deploy/upgrade.sh --origin https://showroom.example.com --base-domain example.com
#
# 注意：本脚本不会删除 /var/lib/showroom；要换库请用 install.sh 的 --restore（且要求数据目录为空）。
set -euo pipefail

ENV_FILE=${ENV_FILE:-/etc/showroom/showroom.env}
APP_DIR=${SHOWROOM_APP_DIR:-/opt/showroom}
DATA_DIR=${SHOWROOM_DATA_DIR:-/var/lib/showroom}
BACKEND_PORT=${SHOWROOM_PORT:-8092}
BASE_DOMAIN=""
ORIGIN=""
EXTRA_ARGS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --origin) ORIGIN="${2:-}"; shift 2 ;;
    --base-domain) BASE_DOMAIN="${2:-}"; shift 2 ;;
    --no-nginx|--with-nginx) EXTRA_ARGS+=("$1"); shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "未知参数：$1"; exit 1 ;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "请用 root 运行：sudo bash $0"; exit 1; }

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$SRC_DIR/deploy/install.sh" ] || { echo "当前目录里没有 deploy/install.sh：$SRC_DIR"; exit 1; }

# 从已安装的 env 文件里补默认值（手工参数优先）
if [ -r "$ENV_FILE" ]; then
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  ORIGIN="${ORIGIN:-${SHOWROOM_ORIGIN:-}}"
  BASE_DOMAIN="${BASE_DOMAIN:-${SHOWROOM_BASE_DOMAIN:-}}"
  BACKEND_PORT="${SHOWROOM_PORT:-$BACKEND_PORT}"
fi
[ -n "$ORIGIN" ] || { echo "缺少对外地址：请在 $ENV_FILE 里有 SHOWROOM_ORIGIN，或用 --origin 指定"; exit 1; }

echo "=== 0/3 目标 ==="
echo "  程序目录 $APP_DIR  数据目录 $DATA_DIR"
echo "  对外地址 $ORIGIN  ${BASE_DOMAIN:+根域 $BASE_DOMAIN }后端端口 $BACKEND_PORT"

echo
echo "=== 1/3 升级前备份数据 ==="
if [ -x "$APP_DIR/deploy/backup.sh" ]; then
  bash "$APP_DIR/deploy/backup.sh"
else
  echo "旧版本没有 deploy/backup.sh：请先确认 $DATA_DIR 已有可用快照再继续。"
fi

echo
echo "=== 2/3 覆盖升级（同参数重跑 install.sh，保留数据）==="
ARGS=(--origin "$ORIGIN")
[ -n "$BASE_DOMAIN" ] && ARGS+=(--base-domain "$BASE_DOMAIN")
[ ${#EXTRA_ARGS[@]} -gt 0 ] && ARGS+=("${EXTRA_ARGS[@]}")
bash "$SRC_DIR/deploy/install.sh" "${ARGS[@]}"

echo
echo "=== 3/3 自检 ==="
systemctl is-active showroom
curl -fsS "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null && echo "后端 /health 正常（127.0.0.1:$BACKEND_PORT）"
HOST_ONLY="$(printf %s "$ORIGIN" | sed -e 's#^[a-z]*://##' -e 's#[:/].*$##')"
if [ -n "$HOST_ONLY" ]; then
  curl -fsS -o /dev/null -w "对外 $ORIGIN/health -> %{http_code}\n" "http://$HOST_ONLY/health" || \
    echo "对外地址未通过（若刚切了证书或 DNS 未生效，稍后可用 deploy/set-origin.sh 再切一次）"
fi
echo
echo "升级完成。数据目录未被改动：$DATA_DIR"
