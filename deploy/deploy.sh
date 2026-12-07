#!/usr/bin/env bash
# 在云服务器上跑一次就装好：依赖、systemd、nginx、备份定时任务。
#
#   cd /opt/homework-loop
#   sudo DOMAIN=hw.example.com bash deploy/deploy.sh
#
# 没域名就先不带 DOMAIN，用 http://服务器IP 访问；备案下来再跑一次带 DOMAIN 的。
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/homework-loop}"
DOMAIN="${DOMAIN:-}"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 或 sudo 运行"; exit 1
fi
if [ ! -f "$APP_DIR/run.py" ]; then
  echo "没找到 $APP_DIR/run.py，先把代码放到 /opt/homework-loop"; exit 1
fi

echo "== 1/7 装系统依赖 =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3-venv python3-pip nginx sqlite3 certbot python3-certbot-nginx

echo "== 2/7 Python 环境 =="
cd "$APP_DIR"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -U pip -q
.venv/bin/pip install -r requirements.txt -q

echo "== 3/7 配置文件 =="
if [ ! -f server/config.json ]; then
  cp server/config.example.json server/config.json
  echo "已生成 server/config.json，记得填 api_key 和 models"
fi
chmod 600 server/config.json

echo "== 4/7 时区 =="
timedatectl set-timezone Asia/Shanghai || true

echo "== 5/7 systemd 服务 =="
install -m 644 deploy/homework-loop.service /etc/systemd/system/homework-loop.service
systemctl daemon-reload
systemctl enable homework-loop
systemctl restart homework-loop
sleep 4

echo "== 6/7 nginx 反向代理 =="
install -m 644 deploy/nginx.conf /etc/nginx/sites-available/homework-loop
if [ -n "$DOMAIN" ]; then
  sed -i "s/server_name _;.*/server_name $DOMAIN;/" /etc/nginx/sites-available/homework-loop
fi
ln -sf /etc/nginx/sites-available/homework-loop /etc/nginx/sites-enabled/homework-loop
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

echo "== 7/7 每日备份 =="
install -m 755 deploy/backup.sh /usr/local/bin/hw-backup.sh
{
  crontab -l 2>/dev/null | grep -v hw-backup.sh || true
  echo "0 3 * * * /usr/local/bin/hw-backup.sh >> /var/log/hw-backup.log 2>&1"
} | crontab -

echo
echo "---- 自检 ----"
echo -n "后端 /api/health: "
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/api/health || true
echo -n "nginx /:         "
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1/ || true
echo
echo "日志：tail -f /var/log/homework-loop.log"
echo "状态：systemctl status homework-loop --no-pager"

if [ -n "$DOMAIN" ]; then
  echo
  echo "== 申请 HTTPS 证书（需要域名已解析到本机） =="
  if certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "admin@$DOMAIN" --redirect; then
    echo "证书装好了：https://$DOMAIN/"
  else
    echo "证书没装上：先确认域名解析生效、80 端口放行，再手动跑 certbot --nginx -d $DOMAIN"
  fi
else
  echo
  echo "还没有域名：先用 http://<服务器公网IP>/ 访问。"
  echo "备案通过后把域名 A 记录指过来，再跑：sudo DOMAIN=你的域名 bash deploy/deploy.sh"
fi
