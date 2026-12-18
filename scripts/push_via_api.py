"""通过 GitHub API 推送（不需要 git push，绕开 github.com 被阻断的问题）。

令牌来源（按顺序）：环境变量 GH_TOKEN、项目根 _pat.txt、项目根 _ghtoken.txt
用法：python scripts/push_via_api.py [仓库名]
已有仓库可设置 PUSH_BASE 为本地改动前的提交号，只发布该提交到 HEAD 的新增和修改。
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = sys.argv[1] if len(sys.argv) > 1 else "homework-loop"
API = "https://api.github.com"
MSG = """知芽：判题策略升级 + 评语编辑 + 随机点名

- 双模型判题改为「一致直接定稿 / 不一致取高置信方结论 / 定稿置信度低于 60% 才退回老师」
- 逐题记录两模型分歧，老师端可看到"已按更可信一方定稿"的提示并随时改判
- 老师可以手改评语，学生端刷新即可看到（summary_edited 留痕）
- 老师端新增随机点名抽签，可只抽这一份还没交的人
- 助教入口从顶栏移到右下角悬浮球；系统更名「知芽」
"""


def token():
    if os.environ.get("GH_TOKEN"):
        return os.environ["GH_TOKEN"].strip()
    for name in ("_pat.txt", "_ghtoken.txt"):
        p = ROOT / name
        if p.exists() and p.read_text(encoding="utf-8").strip():
            return p.read_text(encoding="utf-8").strip()
    print("没有找到令牌：请把 token 存到项目根目录 _pat.txt")
    raise SystemExit(1)


def api(path, tok, method="GET", payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "homework-loop")
    req.add_header("Authorization", "Bearer " + tok)
    if data:
        req.add_header("Content-Type", "application/json")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:300]
            if e.code in (401, 403, 404, 409, 422):
                print("API", e.code, path, detail)
                raise
            if attempt == 2:
                raise
            time.sleep(2)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def ensure_repo(tok, login):
    try:
        return api("/repos/%s/%s" % (login, REPO), tok), True
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    repo = api(
        "/user/repos",
        tok,
        "POST",
        {
            "name": REPO,
            "description": "班级作业批改系统 · 拍照提交 · 双模型交叉判题 · 老师复核",
            "private": False,
            "has_issues": True,
            "has_wiki": False,
        },
    )
    print("仓库已创建")
    time.sleep(3)
    return repo, False


def head_commit(tok, login):
    try:
        return api("/repos/%s/%s/git/ref/heads/main" % (login, REPO), tok)["object"]["sha"]
    except urllib.error.HTTPError:
        return None


def seed_commit(tok, login):
    """空仓库先落一个提交，否则 Git Data API 创建 blob 会 409。"""
    readme = (ROOT / "README.md").read_bytes()
    api(
        "/repos/%s/%s/contents/README.md" % (login, REPO),
        tok,
        "PUT",
        {"message": "init", "content": base64.b64encode(readme).decode()},
    )
    time.sleep(3)
    return head_commit(tok, login)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def push_changes(tok, login, start):
    """以远端现有树为基准，仅应用已提交的修改，检测远端文件冲突。"""
    remote = git("remote", "get-url", "origin").decode().strip().removesuffix(".git")
    if not remote.endswith("/%s/%s" % (login, REPO)):
        raise SystemExit("登录账号或仓库与 origin 不符，已停止")
    root = "/repos/%s/%s" % (login, REPO)
    base = api(root + "/git/ref/heads/main", tok)["object"]["sha"]
    tree = api(root + "/git/trees/" + base + "?recursive=1", tok)
    if tree.get("truncated"):
        raise SystemExit("远端文件清单不完整，已停止")
    remote_files = {item["path"]: item["sha"] for item in tree["tree"]}
    start = git("rev-parse", "--verify", start + "^{commit}").decode().strip()
    end = git("rev-parse", "HEAD").decode().strip()
    if git("diff", "--name-only", "--no-renames", "--diff-filter=D", start, end):
        raise SystemExit("增量发布不处理删除和重命名")
    changes = []
    for rel in git("diff", "--name-only", "-z", start, end).decode().split("\0"):
        if not rel:
            continue
        data = git("show", end + ":" + rel)
        if remote_files.get(rel) == blob_sha(data):
            continue
        if rel in remote_files:
            if not git("ls-tree", start, "--", rel):
                raise SystemExit("远端已存在同名文件：" + rel)
            old = git("show", start + ":" + rel)
            if remote_files[rel] not in {blob_sha(old), blob_sha(old.replace(b"\n", b"\r\n"))}:
                raise SystemExit("远端有不同修改，已停止：" + rel)
        elif git("ls-tree", start, "--", rel):
            raise SystemExit("远端缺少原文件，已停止：" + rel)
        changes.append({"path": rel, "mode": "100644", "type": "blob", "content": data.decode()})
    if not changes:
        print("远端内容已同步", base)
        return
    new_tree = api(root + "/git/trees", tok, "POST", {"base_tree": tree["sha"], "tree": changes})
    msg = git("log", "-1", "--format=%B", end).decode().strip()
    commit = api(root + "/git/commits", tok, "POST",
                 {"message": msg, "tree": new_tree["sha"], "parents": [base]})
    result = api(root + "/git/refs/heads/main", tok, "PATCH", {"sha": commit["sha"], "force": False})
    print("已发布", len(changes), "个文件，提交", result["object"]["sha"])


def main():
    tok = token()
    login = api("/user", tok)["login"]
    print("账号：" + login)
    if os.environ.get("PUSH_BASE"):
        return push_changes(tok, login, os.environ["PUSH_BASE"])

    repo, existed = ensure_repo(tok, login)
    base = head_commit(tok, login)
    if not base:
        base = seed_commit(tok, login)
        print("已落初始提交")

    files = [
        f.strip()
        for f in subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
        ).stdout.split("\n")
        if f.strip()
    ]
    print("文件数：%d" % len(files))

    tree = []
    for i, rel in enumerate(files, 1):
        data = (ROOT / rel).read_bytes()
        blob = api(
            "/repos/%s/%s/git/blobs" % (login, REPO),
            tok,
            "POST",
            {"content": base64.b64encode(data).decode(), "encoding": "base64"},
        )
        tree.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        if i % 10 == 0 or i == len(files):
            print("  上传 %d/%d" % (i, len(files)))

    new_tree = api("/repos/%s/%s/git/trees" % (login, REPO), tok, "POST", {"tree": tree})
    commit = api(
        "/repos/%s/%s/git/commits" % (login, REPO),
        tok,
        "POST",
        {"message": MSG, "tree": new_tree["sha"], "parents": [base]},
    )
    api(
        "/repos/%s/%s/git/refs/heads/main" % (login, REPO),
        tok,
        "PATCH",
        {"sha": commit["sha"], "force": True},
    )

    print("\n完成：" + repo["html_url"])
    print("提交：" + commit["sha"][:12])


if __name__ == "__main__":
    main()
