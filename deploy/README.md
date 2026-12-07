# 部署到云服务器

目标：评审点开链接 3 秒内能打开，关机重启后自己活过来，数据每天有备份。

## 一、买机器

- 2 核 2G、Ubuntu 22.04、40G 系统盘就够（现在整库不到 1MB，照片主要占空间）。
- 安全组/防火墙放行 22、80、443。8000 不要对外开。
- 国内机器绑域名要 ICP 备案（2~3 周，免费）；只想先跑起来可以不绑域名，用 `http://IP` 直接看。

## 二、传代码

```bash
sudo mkdir -p /opt/homework-loop
sudo chown -R $USER:$USER /opt/homework-loop
git clone <你的仓库地址> /opt/homework-loop
cd /opt/homework-loop
```

## 三、一条命令装完

```bash
sudo DOMAIN=hw.example.com bash deploy/deploy.sh
```

没域名就去掉 `DOMAIN=...`。脚本会依次做：装 python3-venv/nginx/sqlite3/certbot → 建虚拟环境装依赖 → 生成并收紧 `server/config.json` 权限 → 设时区 Asia/Shanghai → 装 systemd 并启动 → 配 nginx 反代 → 装每日备份 → 申请证书 → 自检打印三个状态码。

## 四、填密钥

```bash
sudo nano /opt/homework-loop/server/config.json
```

填 `api_key`、`base_url`、`models`（四个批改模型按顺序），保存后：

```bash
sudo systemctl restart homework-loop
curl -s localhost:8000/api/health
```

`{"ok": true, "db": true, "ready": true, ...}` 就是通了。

## 五、导数据（可选）

把本机的 `server/data/app.db` 和 `server/data/uploads/` 传上去，或在服务器上重新建账号：

```bash
scp server/data/app.db user@服务器:/opt/homework-loop/server/data/app.db
scp -r server/data/uploads user@服务器:/opt/homework-loop/server/data/
sudo systemctl restart homework-loop
```

参赛演示建议用**脱敏后的种子数据**，不要直接把真实班级的姓名学号传上去。

## 六、验证清单

| 检查 | 命令 / 动作 | 期望 |
|---|---|---|
| 进程 | `systemctl status homework-loop` | active (running) |
| 健康 | `curl -s localhost:8000/api/health` | ok:true |
| 首页 | 手机 4G 打开 `http://IP/` | 能登录 |
| 学生端 | 手机拍一张交上去 | 5 秒内出分 |
| 助教 | 问一句，看字是否**逐字**出现 | 逐字，不是最后一次性蹦出来 |
| 开机自启 | `sudo reboot` 后等 60 秒再打开 | 自动恢复 |
| 备份 | `ls /opt/backup` | 有 `app-日期.db` |

## 七、常见故障

**502 Bad Gateway** — 后端没起来。`journalctl -u homework-loop -n 50` 看报错，多半是 `config.json` 格式错或端口被占。

**上传报 413** — nginx 的 `client_max_body_size` 太小，`nginx.conf` 里已设 20m，改完 `systemctl reload nginx`。

**助教不出字、转圈很久最后一次性全出来** — `proxy_buffering` 没关。检查 `deploy/nginx.conf` 那三行是否还在。

**时间差 8 小时** — `timedatectl set-timezone Asia/Shanghai`，再 `systemctl restart homework-loop`。

**批改全失败** — 先看 `tail -f /var/log/homework-loop.log` 里的 `[批改]` 行：401/403 是密钥问题，404 是模型名不对，超时是网络到方舟不通。

**磁盘满** — 照片会一直涨。`du -sh /opt/homework-loop/server/data/uploads`，定期清理旧作业，备份里也只留 14 天。

## 八、日常运维

```bash
sudo systemctl restart homework-loop     # 改完代码重启
tail -f /var/log/homework-loop.log       # 看日志
/usr/local/bin/hw-backup.sh              # 手动备份一次
sudo certbot renew --dry-run             # 检查证书自动续期
```

监控：把 `https://你的域名/api/health` 挂到 UptimeRobot（免费版 5 分钟一次），挂了发邮件。
