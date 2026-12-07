#!/usr/bin/env bash
# 每天备份数据库和上传的照片，只留 14 天。
# 装法：install -m 755 deploy/backup.sh /usr/local/bin/hw-backup.sh
# 定时：crontab -e 加一行
#   0 3 * * * /usr/local/bin/hw-backup.sh >> /var/log/hw-backup.log 2>&1
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/homework-loop}"
BAK_DIR="${BAK_DIR:-/opt/backup}"
KEEP_DAYS="${KEEP_DAYS:-14}"
TS="$(date +%F)"

mkdir -p "$BAK_DIR"

# SQLite 在线备份：拷 .db 文件在写入时可能拷到半截，.backup 才安全
sqlite3 "$APP_DIR/server/data/app.db" ".backup '$BAK_DIR/app-$TS.db'"

# 照片：单独打包，避免越滚越大
if [ -d "$APP_DIR/server/data/uploads" ]; then
  tar czf "$BAK_DIR/uploads-$TS.tar.gz" -C "$APP_DIR/server/data" uploads
fi

# 清掉过期备份
find "$BAK_DIR" -maxdepth 1 -type f -mtime "+$KEEP_DAYS" -delete

echo "[$(date '+%F %T')] backup ok -> $BAK_DIR/app-$TS.db"
