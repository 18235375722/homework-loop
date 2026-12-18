# -*- coding: utf-8 -*-
"""本轮改造的自检：判题合成规则、置信度阈值、评语编辑接口、抽签用名单。
在临时数据库上跑，不碰真实数据。
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db  # noqa: E402

# 先把数据层指向临时目录，再导入 app（app 导入时会 init 建表）
tmp = tempfile.TemporaryDirectory(prefix="hl-test-")
tmpdir = Path(tmp.name)
db.DB_PATH = tmpdir / "app.db"

from fastapi.testclient import TestClient  # noqa: E402

from server import app as appmod  # noqa: E402,触发 db.init()
from server import grader  # noqa: E402

db.add_user("student", "01", "示例同学", "test001")
uid = db.students()[0]["id"]
tid = db.add_task("示例小测", "数学", "", "", "")
sid = db.add_sub(tid, uid, "01", "示例同学", "", 100, "")
db.add_items(sid, [{"no": "1", "point": "函数", "correct": False, "confidence": .9}])
db.set_sub_result(sid, "ok", 0, "", "请订正")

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

print("\n[4] 校验方漏读一题 → 只退那一题，其余照常定稿")
ra = {"items": [item(1, True, .9), item(2, True, .9)]}
rb = {"items": [item(1, True, .9)]}
n = grader._merge(ra, rb)
check("漏读的那题退回", ra["items"][1]["need_review"] == 1 and ra["items"][1]["disagree"] == 1)
check("读到的题不跟着退回", ra["items"][0]["need_review"] == 0)
check("分歧计数只算漏读的题", n == 1, f"n={n}")

print("\n[4b] 校验方多读出一道大题 → 整卷退回")
ra = {"items": [item(1, True, .9)]}
rb = {"items": [item(1, True, .9), item(2, True, .9)]}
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
check("subs.verify 存在", "verify" in cols_subs)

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

# ---------- 5. 错题本 / 我的班级 ----------
print("\n[9] 错题本数据")
db.add_user("student", "test9", "测试同学", "123456")
c = db.conn()
row = c.execute("SELECT id FROM users WHERE username='test9'").fetchone()
c.close()
stu2_uid = row["id"]
stu2 = TestClient(appmod.app)
stu2.cookies.set("sid", db.create_session(stu2_uid))
subs_ok = [s for s in db.list_subs(db.active_task()["id"]) if s["status"] in ("ok", "check")]
owner_uid = subs_ok[0]["uid"] if subs_ok else None
book = db.wrong_book(owner_uid)[0] if owner_uid else None
check("wrong_book 能取到一个学生", bool(book), (book or {}).get("name", ""))
if book:
    check("错题都是判错的", all(not w.get("correct", 0) for w in book["wrongs"]))
    check("有知识点归并", isinstance(book["points"], list), book["points"])

r = stu2.get("/api/wrongbook")
check("学生取自己错题本 200", r.status_code == 200 and r.json().get("ok"), r.status_code)
check("学生看不到别人的", r.json()["student"]["uid"] == stu2_uid)
if book and owner_uid:
    r = cli.get(f"/api/wrongbook?uid={owner_uid}")
    check("老师按 uid 取学生错题本", r.status_code == 200 and r.json()["student"]["uid"] == owner_uid)
check("老师不指定 uid 会被要求指定", cli.get("/api/wrongbook").status_code == 400)

print("\n[10] 我的班级")
r = cli.get("/api/class")
cj = r.json()
check("班级接口 200", r.status_code == 200 and cj.get("ok"), r.status_code)
check("含学生列表", isinstance(cj.get("students"), list), f"{len(cj.get('students', []))} 人")
check("含薄弱点排行", isinstance(cj.get("weak"), list), f"{len(cj.get('weak', []))} 项")
if cj.get("weak"):
    rates = [w["rate"] for w in cj["weak"]]
    check("薄弱点按错误率降序", rates == sorted(rates, reverse=True), rates[:3])

# 学生不能看班级
check("学生访问班级被拒", stu2.get("/api/class").status_code == 403)

print("\n[11] 举一反三")
called = {"n": 0}
def fake_similar(item):
    called["n"] += 1
    return [{"q": f"变式{i}（{item['point']}）", "a": f"答案{i}", "tip": "要点"} for i in (1, 2, 3)]
appmod.grader.make_similar = fake_similar

target_item = book["wrongs"][0]["id"] if book and book["wrongs"] else None
if target_item:
    db.set_item_similar(target_item, "")   # 先清缓存，确保测的是现算
    r = cli.post(f"/api/items/{target_item}/similar", json={})
    j = r.json()
    check("老师取变式题 200", r.status_code == 200 and len(j.get("items", [])) == 3, r.status_code)
    check("首次是现算的", j.get("cached") is False)
    r2 = cli.post(f"/api/items/{target_item}/similar", json={})
    j2 = r2.json()
    check("第二次命中缓存", j2.get("cached") is True)
    check("只调用了一次模型", called["n"] == 1, f"call={called['n']}")
    check("缓存写进库里", bool(db.item_by_id(target_item)["similar"]))
    check("别的学生不能用", stu2.post(f"/api/items/{target_item}/similar", json={}).status_code == 403)

print("\n[12] 小问拆分方式不同也能对齐：17(4) vs 17(4)①/②")
n, its = run_merge([item("17(4)", True, .9)],
                   [item("17(4)①", True, .9), item("17(4)②", True, .8)])
check("整组结论一致 → 不算分歧", n == 0, f"n={n}")
check("置信度取整组较低", abs(its[0]["confidence"] - .8) <= .01, its[0]["confidence"])
check("一致就不退回", its[0]["need_review"] == 0)
n, its = run_merge([item("17(4)", True, .9)],
                   [item("17(4)①", False, .8), item("17(4)②", True, .8)])
check("整组结论不同 → 记 1 处分歧", n == 1, f"n={n}")
check("取更自信的初判（判对）", its[0]["correct"] is True)
check("置信度打九折", abs(its[0]["confidence"] - .81) <= .01, its[0]["confidence"])
check("仍达 60% 不退回", its[0]["need_review"] == 0)

print("\n" + "=" * 46)
print(f"通过 {len(ok)} 项，失败 {len(bad)} 项")
if bad:
    for b in bad:
        print("  ✗", b)
    sys.exit(1)
print("全部通过")
