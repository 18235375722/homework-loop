"""GitHub 登录 + 建仓库 + 首推。

用法：python scripts/gh_login.py [仓库名]
首次会显示一个 8 位验证码，打开 https://github.com/login/device 输入即可。
令牌只存在本机 _ghtoken.txt（已 gitignore），不会进仓库。
"""
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CLIENT_ID = "178c6fc778ccc68e1d6a"  # GitHub CLI 的公开 OAuth 应用
ROOT = Path(__file__).resolve().parent.parent
TOKEN_FILE = ROOT / "_ghtoken.txt"
REPO = sys.argv[1] if len(sys.argv) > 1 else "homework-loop"


def api(path, token=None, method="GET", payload=None):
    url = "https://api.github.com" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "homework-loop")
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
        return json.loads(body) if body else {}


def device_login():
    req = urllib.request.Request(
        "https://github.com/login/device/code",
        data=urllib.parse.urlencode({"client_id": CLIENT_ID, "scope": "repo workflow"}).encode(),
        headers={"Accept": "application/json", "User-Agent": "homework-loop"},
    )
    d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    if "user_code" not in d:
        print("获取验证码失败：", d)
        return None
    print("\n  打开 " + d["verification_uri"])
    print("  输入验证码：  " + d["user_code"] + "\n")
    interval = max(5, int(d.get("interval", 5)))
    deadline = time.time() + 900
    while time.time() < deadline:
        time.sleep(interval)
        req = urllib.request.Request(
            "https://github.com/login/oauth/access_token",
            data=urllib.parse.urlencode(
                {
                    "client_id": CLIENT_ID,
                    "device_code": d["device_code"],
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                }
            ).encode(),
            headers={"Accept": "application/json", "User-Agent": "homework-loop"},
        )
        r = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
        if r.get("access_token"):
            TOKEN_FILE.write_text(r["access_token"], encoding="utf-8")
            return r["access_token"]
        if r.get("error") == "slow_down":
            interval += 5
        elif r.get("error") != "authorization_pending":
            print("授权失败：", r.get("error"), r.get("error_description", ""))
            return None
    print("等待超时，重跑本脚本即可。")
    return None


def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        print("git", " ".join(args), "失败：", (r.stderr or r.stdout)[-400:])
        raise SystemExit(1)
    return r


def main():
    token = TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else None
    if not token:
        token = device_login()
        if not token:
            return
    try:
        me = api("/user", token)
    except urllib.error.HTTPError as e:
        print("令牌无效（%s），删除 %s 后重跑" % (e.code, TOKEN_FILE.name))
        return
    login = me["login"]
    print("已登录：" + login)

    try:
        repo = api("/repos/%s/%s" % (login, REPO), token)
        print("仓库已存在：" + repo["html_url"])
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        repo = api(
            "/user/repos",
            token,
            "POST",
            {
                "name": REPO,
                "description": "班级作业批改系统 · 拍照提交 · 双模型交叉判题 · 老师复核",
                "private": False,
                "has_issues": True,
                "has_wiki": False,
            },
        )
        print("仓库已创建：" + repo["html_url"])

    auth = "x-access-token:" + token
    remote = "https://" + auth + "@github.com/" + login + "/" + REPO + ".git"
    git("remote", "remove", "origin", check=False)
    git("remote", "add", "origin", remote)
    git("push", "-u", "origin", "main")
    git("remote", "set-url", "origin", "https://github.com/%s/%s.git" % (login, REPO))
    print("\n完成：" + repo["html_url"])


if __name__ == "__main__":
    main()
