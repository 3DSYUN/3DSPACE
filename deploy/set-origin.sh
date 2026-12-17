#!/usr/bin/env bash
# 修改对外访问地址并重启服务。启用 HTTPS 后用它从 http:// 切到 https://。
#
# 用法：sudo bash /opt/showroom/deploy/set-origin.sh https://3d.savewater.net.cn
set -euo pipefail

NEW="${1:-}"
ENV_FILE=${ENV_FILE:-/etc/showroom/showroom.env}

[ -n "$NEW" ] || { echo "用法：sudo bash $0 <http://或https://地址>"; exit 1; }
case "$NEW" in
  http://*|https://*) ;;
  *) echo "地址必须以 http:// 或 https:// 开头：$NEW"; exit 1 ;;
esac
case "${NEW#*://}" in
  */*|*\?*|*@*|*" "*) echo "地址不能包含路径、参数、空格或账号：$NEW"; exit 1 ;;
esac
[ "$(id -u)" -eq 0 ] || { echo "请用 root 运行：sudo bash $0 $NEW"; exit 1; }
[ -f "$ENV_FILE" ] || { echo "找不到 $ENV_FILE，请先运行 deploy/install.sh"; exit 1; }

# 域名不区分大小写，浏览器发出的是小写；统一成小写避免误判
NEW="$(printf '%s' "$NEW" | tr '[:upper:]' '[:lower:]')"

if grep -q '^SHOWROOM_ORIGIN=' "$ENV_FILE"; then
  sed -i "s#^SHOWROOM_ORIGIN=.*#SHOWROOM_ORIGIN=$NEW#" "$ENV_FILE"
else
  echo "SHOWROOM_ORIGIN=$NEW" >> "$ENV_FILE"
fi

systemctl restart showroom
sleep 1
systemctl --no-pager --lines=5 status showroom || true
echo
echo "对外地址已改为：$NEW"
echo "请用这个地址在浏览器里打开（地址不一致会被程序拒绝，显示「请求来源不正确」）。"
