# -*- coding: utf-8 -*-
"""本轮改造的自检：判题合成规则、置信度阈值、评语编辑接口、抽签用名单。
在数据库副本上跑，不碰真实数据。
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db  # noqa: E402

# 先把数据层指向副本，再导入 app（app 导入时会 init 建表）
tmpdir = Path(tempfile.mkdtemp(prefix="hl-test-"))
shutil.copy(ROOT / "server" / "data" / "app.db", tmpdir / "app.db")
db.DB_PATH = tmpdir / "app.db"

from fastapi.testclient import TestClient  # noqa: E402

from server import app as appmod  # noqa: E402,触发 db.init()
from server import grader  # noqa: E402

ok = []
bad = []


def check(name, cond, extra=""):
    (ok if cond else bad).append(f"{name} {extra}".strip())
    print(("  OK  " if cond else " FAIL ") + name + (f"  {extra}" if extra else ""))


# ---------- 1. 判题合成 ----------
def item(no, correct, conf):
    return {"no": no, "point": "P", "answer": "A", "correct_answer": "B",
            "correct": correct, "error_type": "" if correct else "计算错",
            "analysis": "", "confidence": conf, "need_review": 0}


def run_merge(a, b):
    ra = {"items": [dict(x) for x in a]}
    rb = {"items": [dict(y) for y in b]}
    n = grader._merge(ra, rb)
    return n, ra["items"]


print("\n[1] 两模型一致 → 直接定稿")
n, its = run_merge([item(1, True, .92), item(2, False, .85)],
                   [item(1, True, .88), item(2, False, .9)])
check("无分歧计数", n == 0, f"disagree={n}")
check("置信度取较低方", its[0]["confidence"] == .88, f"= {its[0]['confidence']}")
check("不退回老师", all(i["need_review"] == 0 for i in its))

print("\n[2] 两模型不一致，一方明显更自信 → 出高置信方结论")
n, its = run_merge([item(1, True, .95)], [item(1, False, .55)])
check("记 1 题分歧", n == 1)
check("采纳高置信方(判对)", its[0]["correct"] is True)
check("置信度打九折", abs(its[0]["confidence"] - .85) <= .01, f"= {its[0]['confidence']}")
check("仍达 60% → 不退回", its[0]["need_review"] == 0)

print("\n[3] 两模型不一致且都不自信 → 退回老师")
n, its = run_merge([item(1, True, .62)], [item(1, False, .60)])
check("置信度 %.3f 低于 0.6" % its[0]["confidence"], its[0]["confidence"] < db.REVIEW_CONF)
check("标记退回", its[0]["need_review"] == 1)
check("标记分歧", its[0]["disagree"] == 1)

print("\n[4] 题数对不上 → 整卷退回")
ra = {"items": [item(1, True, .9), item(2, True, .9)]}
rb = {"items": [item(1, True, .9)]}
grader._merge(ra, rb)
check("全部退回", all(i["need_review"] == 1 for i in ra["items"]))

print("\n[5] 阈值统一为 0.60")
check("db.REVIEW_CONF", db.REVIEW_CONF == 0.60, db.REVIEW_CONF)
check("app.CONF_THRESHOLD", appmod.CONF_THRESHOLD == 0.60, appmod.CONF_THRESHOLD)

# ---------- 2. 数据库迁移 ----------
print("\n[6] 表结构迁移")
c = db.conn()
cols_items = {r[1] for r in c.execute("PRAGMA table_info(items)")}
cols_subs = {r[1] for r in c.execute("PRAGMA table_info(subs)")}
c.close()
check("items.disagree 存在", "disagree" in cols_items)
check("subs.summary_edited 存在", "summary_edited" in cols_subs)

# ---------- 3. 评语编辑接口 ----------
print("\n[7] 评语编辑接口")
teacher = next((u for u in db.students() if u), None)
c = db.conn()
row = c.execute("SELECT id FROM users WHERE role='teacher' LIMIT 1").fetchone()
c.close()
tuid = row["id"] if row else (teacher["uid"] if teacher else None)
token = db.create_session(tuid) if tuid else ""
cli = TestClient(appmod.app)
cli.cookies.set("sid", token)

subs = db.list_subs(db.active_task()["id"])
target = next((s for s in subs if s["status"] in ("ok", "check")), subs[0])
old = db.sub_detail(target["id"])["summary"]

r = cli.post(f"/api/subs/{target['id']}/summary", json={"text": "自检评语：书写工整，注意审题。"})
check("老师改评语 200", r.status_code == 200, r.text[:80])
d = db.sub_detail(target["id"])
check("内容已更新", d["summary"].startswith("自检评语"))
check("summary_edited=1", d["summary_edited"] == 1)

db.set_summary(target["id"], old)
check("已还原原评语", db.sub_detail(target["id"])["summary"] == old)

# 未登录不能改
anon = TestClient(appmod.app)
r = anon.post(f"/api/subs/{target['id']}/summary", json={"text": "x"})
check("未登录被拒", r.status_code in (401, 403), r.status_code)

# ---------- 4. 抽签用名单 ----------
print("\n[8] 抽签名单")
st = cli.get("/api/state").json()
check("state 返回学生名单", len(st.get("students", [])) >= 1, f"{len(st.get('students', []))} 人")
check("名单含姓名", all("name" in x for x in st["students"]))

print("\n" + "=" * 46)
print(f"通过 {len(ok)} 项，失败 {len(bad)} 项")
if bad:
    for b in bad:
        print("  ✗", b)
    sys.exit(1)
print("全部通过")