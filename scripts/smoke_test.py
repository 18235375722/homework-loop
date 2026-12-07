"""端到端自检：只依赖标准库，运行 python scripts/smoke_test.py 即可。

覆盖：建任务 → 文字提交 → 照片提交（质检） → 复核 → 释放 → 学生查分 → 导出 HTML。
需要先启动服务：python run.py
"""

import json
import os
import sys
import urllib.request
import urllib.error
import uuid

BASE = os.environ.get("BASE", "http://127.0.0.1:8000")


def request(path, method="GET", data=None, headers=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            return resp.status, (body if raw else json.loads(body.decode("utf-8") or "null"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")


def post_json(path, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return request(path, "POST", data, {"Content-Type": "application/json"})


def multipart(fields, files):
    """fields: {name: value}；files: {name: (filename, bytes, mime)}"""
    boundary = "----smoke" + uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for k, (fname, content, mime) in files.items():
        body += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode() + content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def main():
    ok = 0

    def check(name, cond, extra=""):
        nonlocal ok
        print(("  ✅ " if cond else "  ❌ ") + name + (f"  {extra}" if extra else ""))
        if cond:
            ok += 1

    print(f"目标服务：{BASE}")

    code, task = post_json("/api/tasks", {"title": "自检任务", "subject": "数学", "deadline": "2026-12-31 18:00"})
    check("创建任务", code == 200 and task.get("code"), task)
    tc = task["code"]

    # 连提 5 份，既覆盖质检分支，也大概率出现一份"低可信度"样本
    statuses = []
    for i in range(5):
        body, hdr = multipart(
            {"student_name": f"自检学生{i+1}", "student_no": f"0{i+1}", "text_answer": "第1题 x=3"},
            {"photo": (f"0{i+1}_screenshot.png", b"\x89PNG\r\n\x1a\n" + bytes([i]) * (6000 + i * 3000), "image/png")},
        )
        code, res = request(f"/api/tasks/{tc}/submit", "POST", body, hdr)
        statuses.append(res.get("status") if isinstance(res, dict) else res)
    check("照片提交（含质检）", code == 200 and all(s in ("passed", "low_confidence", "unrecognizable") for s in statuses), statuses)

    code, subs = request(f"/api/tasks/{tc}/submissions")
    check("提交列表", code == 200 and len(subs) >= 1, f"{len(subs)} 条")

    low = [s for s in subs if s["status"] == "low_confidence"]
    if low:
        qno = low[0]["conflicts"][0]
        code, rev = post_json(f"/api/submissions/{low[0]['id']}/review",
                              {"action": "confirm", "corrections": [{"qno": qno, "teacher_correct": True}]})
        check("教师复核", code == 200 and rev.get("review_status") == "reviewed", rev)
    else:
        print("  ⚠️ 本次没有低可信度样本，跳过复核（可多提交几次）")

    code, rel = request(f"/api/tasks/{tc}/release", "POST")
    check("释放结果", code == 200 and rel.get("released", 0) >= 1, rel)

    code, mine = request(f"/api/tasks/{tc}/my-result?student_no=01")
    check("学生端可见已释放结果", code == 200 and mine.get("released") is True)

    code, html = request(f"/api/tasks/{tc}/handout", raw=True)
    check("导出讲评提纲", code == 200 and "讲评提纲" in html.decode("utf-8", "ignore"))

    print(f"\n通过 {ok} 项检查")


if __name__ == "__main__":
    sys.exit(main())
