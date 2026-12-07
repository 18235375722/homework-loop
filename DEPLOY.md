# 用 GitHub 让网站随时能打开

## 先说结论

**GitHub Pages 放不了这套东西。**Pages 只能托管纯静态文件（HTML/CSS/JS），而你这套要跑 Python 服务、要读写 SQLite、要用密钥调批改接口——Pages 一样都提供不了。

GitHub 在这里的正确角色是**代码仓库 + 自动部署触发器**：代码放 GitHub，平台从 GitHub 拉代码、构建、跑起来。真正让网站 24 小时在线的，是平台背后那台不关机的机器。

所以问题不是"怎么用 GitHub 托管"，而是"**用 GitHub 接到哪台机器上**"。三条路：

| 方案 | 成本 | 稳定性 | 数据 | 国内访问 |
|---|---|---|---|---|
| 国内轻量云服务器 | 约百元/年 | 最稳，不睡 | 在自己磁盘，长期保留 | 快 |
| 免费云平台（Render / Zeabur / HF Spaces） | 0 元 | 会休眠，首次打开等 30~60 秒 | **重启/重新部署就清空** | 一般 |
| GitHub Codespaces | 免费额度内 | 30 分钟无操作自动停，地址会变 | 关掉即丢 | 慢，常打不开 |

**要真收作业，选第一个。**只想让人随时能点开看看效果，第二个够用。

---

## 方案一：国内轻量云服务器（推荐）

1. 买一台 2 核 2G 的轻量应用服务器（阿里云 / 腾讯云，Ubuntu 22.04）
2. 安全组里放行 **8000** 端口
3. 登录服务器后：

```bash
sudo apt update && sudo apt install -y python3-pip git
git clone https://github.com/你的用户名/作业批改系统.git
cd 作业批改系统
pip3 install -r requirements.txt

# 密钥走环境变量，不要写进文件
export GRADE_API_KEY="你的密钥"
export GRADE_MODEL="doubao-seed-2-1-lite-260915"
export GRADE_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"
export GRADE_TIMEOUT=180

nohup python3 run.py > app.log 2>&1 &
```

4. 浏览器打开 `http://服务器公网IP:8000`，用 `teacher / 123456` 登录，**第一件事改密码**
5. 想开机自启，把上面几条写进 systemd 服务，或者在 `~/.bashrc` 里加个启动脚本

> 用 IP + 端口访问**不需要备案**，只有绑域名走 80/443 才要。想用短域名再加域名和 Nginx 反代。

## 方案二：免费云平台（Dockerfile 已备好）

项目根目录已经有 `Dockerfile` 和 `.dockerignore`，主流平台都能直接识别，不用改代码。

以 Zeabur / Render 为例：

1. 代码推到 GitHub（见下面命令）
2. 平台里 New Project → 选这个仓库 → 它读 `Dockerfile` 自动构建
3. 环境变量填上和方案一一样的那 4 个 `GRADE_*`
4. 部署完拿到一个 `https://xxx.zeabur.app` 之类的固定地址

**必须知道的坑**：

- 免费实例**闲置十几分钟会休眠**，下次有人打开要等半分钟唤醒，学生体验就是"点了没反应"
- 免费实例的磁盘是临时的，**重新部署一次，学生账号和已交的作业全没了**；照片也存在那个临时盘里
- 想保住数据，得挂持久卷（Hugging Face 每月 5 美元，Render 的 Disk 另收费），算下来不比云服务器便宜

## 方案三：GitHub Codespaces（只适合演示）

在 GitHub 仓库页点 Code → Codespaces → 创建，装好依赖后跑 `python run.py`，把 8000 端口设为 Public，会得到一个 `https://xxx-8000.app.github.dev` 的地址。

免费额度用完之后按小时计费，而且**30 分钟不操作就停**，地址会变，不适合真收作业。

---

## 推代码到 GitHub

在 `homework-loop` 目录里执行：

```bash
git init
git add .
git commit -m "作业批改系统：双端登录 + 拍照批改 + 讲评导出"
git branch -M main
git remote add origin https://github.com/你的用户名/作业批改系统.git
git push -u origin main
```

`.gitignore` 已经排掉了这些东西，不会误传：

- `server/config.json`（你的密钥）
- `server/data/`（数据库和学生交的照片）
- `tools/cpolar/`、`tools/cpolar_token.txt`（穿透工具与 token）
- `.venv/`、日志、早期演示页

**密钥一律用环境变量传**，别为了图省事把 `config.json` 传上去。一旦提交过，GitHub 的历史里会一直留着，删掉文件也没用。

---

## 上云之后，内网穿透就可以不用了

云服务器本身就是公网可达的，`外网访问.bat` 和 cpolar 那套只有在本机跑服务时才需要。两条路二选一，不要同时开。
