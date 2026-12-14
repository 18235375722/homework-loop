#!/usr/bin/env bash
set -e
cd /opt/homework-loop
git fetch origin --quiet
git reset --hard origin/main
systemctl restart homework-loop
sleep 4
systemctl is-active homework-loop
ls -l server/static/app.html server/app.py server/db.py
tail -n 6 /var/log/homework-loop.log