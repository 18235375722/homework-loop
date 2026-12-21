"""教师讲评工作台。分层依据和复测记录独立于原作业成绩。"""
import json
import math
import statistics
from collections import Counter
from contextlib import closing
from datetime import date, timedelta

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from . import db, grader
from .equivalence import equivalent


def pct(n, total):
    return round(n * 100 / total, 1) if total else None


def final_subs(tid=None):
    return db._latest_ok_subs("AND s.task_id=?", (tid,)) if tid is not None else db._latest_ok_subs()


def matrix(tid):
    subs = final_subs(tid)
    items = db._items_of([s["id"] for s in subs], compact=True)
    people = []
    agg = {}
    for s in subs:
        cells = {}
        for i in items.get(s["id"], []):
            p = i["point"] or "综合"
            b = agg.setdefault(p, dict(point=p, wrong=0, total=0, affected=0, causes=Counter()))
            cell = cells.setdefault(p, dict(total=0, wrong=0, sid=s["id"], numbers=[]))
            b["total"] += 1
            cell["total"] += 1
            if not i["correct"]:
                b["affected"] += int(not cell["wrong"])
                b["wrong"] += 1
                b["causes"][i["error_type"] or "未分类"] += 1
                cell["wrong"] += 1
                cell["numbers"].append(i["no"])
        people.append(dict(uid=s["uid"], no=s["no"], name=s["name"], cells=cells))
    for b in agg.values():
        b["cause"] = next(iter(b.pop("causes").most_common(1)), ("暂无",))[0]
        b["rate"] = pct(b["wrong"], b["total"])
    return people, sorted(agg.values(), key=lambda b: (-b["affected"], -b["rate"], b["point"]))


def quality(tid):
    # 旧题缺少原始事件，不能把教师核定后的结果冒充自动判读。
    with closing(db.conn()) as c:
        records = c.execute("SELECT i.fixed,i.changed,i.reason,i.need_review,i.conf,i.disagree FROM items i JOIN v_subs s ON s.id=i.sub_id "
                            "WHERE s.task_id=? AND s.status IN ('ok','check') AND s.verify!='pending'", (tid,)).fetchall()
        audits = c.execute("SELECT a.*,e.verdict AS first_vote FROM audits a JOIN items i ON i.id=a.item_id "
                           "JOIN v_subs s ON s.id=i.sub_id LEFT JOIN grade_events e ON e.item_id=i.id "
                           "AND e.stage IN ('初判','单次判读') WHERE s.task_id=?", (tid,)).fetchall()
        trial = c.execute("SELECT * FROM trials WHERE task_id=?", (tid,)).fetchone()
    subs = db.list_subs(tid)
    elapsed = sorted(s["elapsed"] for s in subs if s["elapsed"] is not None)
    fixed = sum(r["fixed"] for r in records)
    changed = sum(r["changed"] for r in records)
    reasons = Counter(r["reason"] or "待核对" for r in records if (r["need_review"] or r["conf"] < db.REVIEW_CONF) and not r["fixed"])
    auto = [r for r in audits if r["auto"]]
    return dict(total=len(records), fixed=fixed, changed=changed, changed_rate=pct(changed, fixed),
                pending=sum(reasons.values()), reasons=reasons.most_common(), disagree=sum(r["disagree"] for r in records),
                failures=sum(s["verify"]=="failed" for s in subs), measured=len(elapsed),
                single=sum(s["verify"]=="single" for s in subs),
                median=round(statistics.median(elapsed),1) if elapsed else None,
                p95=elapsed[math.ceil(.95*len(elapsed))-1] if elapsed else None,
                evaluated=len(audits), first=pct(sum(r["first_vote"]==r["label"] for r in audits), len(audits)),
                agreement=pct(sum(r["prediction"]==r["label"] for r in audits),len(audits)),
                auto_n=len(auto), auto_rate=pct(sum(r["prediction"]==r["label"] for r in auto),len(auto)),
                trial=dict(trial) if trial else None)


def weekly():
    today = date.today()
    start = (today - timedelta(days=6)).isoformat()
    rows = [s for s in final_subs() if s["at"][:10] >= start]
    counts = Counter()
    subjects = Counter()
    for sub in rows:
        subjects[sub["subject"] or "未分类"] += 1
    for group in db._items_of([s["id"] for s in rows], compact=True).values():
        for item in group:
            if not item["correct"]:
                counts[item["point"] or "综合"] += 1
    with closing(db.conn()) as c:
        reviews = c.execute("SELECT count(*) FROM grade_events WHERE sid IN (SELECT id FROM v_subs) AND stage='教师核定' AND at>=?", (start,)).fetchone()[0]
        responses = c.execute("SELECT count(*),sum(correct) FROM practices WHERE lesson IN (SELECT id FROM v_lessons) AND at>=?", (start,)).fetchone()
    return dict(start=start, end=today.isoformat(), tasks=len({s["task_id"] for s in rows}),
                people=len({s["uid"] for s in rows}), subs=len(rows), subjects=subjects.most_common(),
                average=round(statistics.mean(s["score"] for s in rows),1) if rows else None,
                weak=counts.most_common(6), reviewed=reviews, attempts=responses[0], hits=responses[1] or 0)


def lesson_details(c, lid):
    l = c.execute("SELECT * FROM v_lessons WHERE id=?", (lid,)).fetchone()
    if not l:
        raise HTTPException(404, "找不到讲评课")
    lesson = dict(l)
    lesson["cards"] = json.loads(l["cards"])
    people = [dict(r) for r in c.execute(
        "SELECT t.*,u.name,u.username AS no FROM targets t JOIN users u ON t.uid=u.id "
        "WHERE t.lesson=? ORDER BY u.username", (lid,))]
    history = {}
    for row in c.execute("SELECT p.*,EXISTS(SELECT 1 FROM practice_reviews a WHERE a.practice=p.id) AS reviewed FROM practices p WHERE lesson=? ORDER BY id", (lid,)):
        history.setdefault(row["uid"], []).append(dict(row))
    for p in people:
        p["history"] = history.get(p["uid"], [])
    lesson["today"] = date.today().isoformat()
    lesson["people"] = people
    return lesson


def clean(text, size=300):
    if not isinstance(text,str) or not text.strip() or len(text)>size:
        raise HTTPException(400, f"请完整填写内容，每项最多 {size} 字")
    return text.strip()


def cards_from(data):
    if not isinstance(data,list) or len(data)!=5 or not all(isinstance(c,dict) for c in data):
        raise HTTPException(400,"需要三道分层题与两道复测题")
    return [dict(q=clean(x.get("q")), a=clean(x.get("a"),100)) for x in data]


def suggest(subject, point, cause):
    prompt = f"""为{subject}课堂的「{point}」准备5分钟讲评，主要错因是{cause}。
只输出 JSON 对象，guide 是80字内讲评建议。cards为5个对象组成的数组，每个对象含q题干和a标准答案。
依次为基础、巩固、挑战、3天后复测、7天后复测。5道题均需独立完整，考点相同，
不重复且只有唯一简短答案，能在纸上完成。数学题优先使用有理数答案。不要包含学生姓名和答案提示。"""
    try:
        data = grader._json(grader._post([{"role":"user","content":prompt}],1500))
        return dict(guide=clean(data["guide"],500), cards=cards_from(data["cards"]))
    except Exception:
        raise HTTPException(503,"暂时无法出题，可继续手动编写")


def mark(c, lid, uid, step, response, paper, *, simulated_at=None):
    at = simulated_at or db.now()
    day = date.fromisoformat(at[:10]) if simulated_at else date.today()
    target = c.execute("SELECT t.*,l.cards,l.published FROM targets t JOIN v_lessons l ON t.lesson=l.id "
                       "WHERE t.lesson=? AND t.uid=?", (lid,uid)).fetchone()
    if type(step) is not int or not target or target["step"]!=step or step not in (0,1,2) or target["due"]>day.isoformat():
        raise HTTPException(409, "任务已更新或尚未到复测日期，请刷新")
    level = target["level"] if not step else 2+step
    card = json.loads(target["cards"])[level]
    if paper is not None:
        if not isinstance(paper,bool):
            raise HTTPException(400,"请核对纸笔结果")
        ok = paper
        answer = ""
    else:
        answer = clean(response,100)
        ok = answer == card["a"] or equivalent(answer, card["a"]) is True
    c.execute("INSERT INTO practices(lesson,uid,step,level,response,correct,at,via) VALUES(?,?,?,?,?,?,?,?)",
              (lid,uid,step,level,answer,int(ok),at,"模拟" if simulated_at else ("纸笔" if paper is not None else "在线")))
    due = (day+timedelta(days=(3,4,0)[step])).isoformat()
    c.execute("UPDATE targets SET step=step+1,due=? WHERE lesson=? AND uid=?", (due,lid,uid))
    return dict(correct=ok, answer=card["a"], due=due)


def register(app, need, static):
    def teacher(r):
        u = need(r, "teacher")
        if not u:
            raise HTTPException(403, "仅教师可操作")
        return u

    @app.get("/studio.js")
    def code():
        return FileResponse(static/"studio.js", media_type="text/javascript", headers={"Cache-Control":"no-store"})

    @app.get("/studio.css")
    def styles():
        return FileResponse(static/"studio.css", media_type="text/css", headers={"Cache-Control":"no-store"})

    @app.get("/api/studio/{tid}")
    def studio(request: Request, tid:int):
        teacher(request)
        if tid and not db.task_by_id(tid):
            raise HTTPException(404,"此作业不在当前班级或学科")
        people, points = matrix(tid)
        with closing(db.conn()) as c:
            lessons = [dict(r) for r in c.execute(
                "SELECT l.id,l.point,l.title,l.published,count(*) AS n,sum(t.step>0) AS done FROM v_lessons l "
                "JOIN targets t ON l.id=t.lesson WHERE l.task_id=? GROUP BY l.id ORDER BY l.id DESC",(tid,))]
            history = c.execute(
                "SELECT l.id,l.point FROM v_lessons l JOIN v_tasks t ON l.task_id=t.id "
                "WHERE t.subject=(SELECT subject FROM v_tasks WHERE id=?) AND t.paper!='' "
                "AND EXISTS(SELECT 1 FROM targets x WHERE x.lesson=l.id AND x.step=3) "
                "ORDER BY l.id DESC LIMIT 1", (tid,)).fetchone()
            queue = [dict(r) for r in c.execute("SELECT sid,state,retries FROM grade_jobs g "
                                               "JOIN v_subs s ON s.id=g.sid WHERE s.task_id=? ORDER BY sid",(tid,))]
        return dict(people=people, points=points, quality=quality(tid), week=weekly(), lessons=lessons,
                    today=date.today().isoformat(), queue=queue, example=dict(history) if history else None)

    @app.post("/api/studio/{tid}/trial")
    def trial(request:Request, tid:int, payload:dict):
        teacher(request)
        vals = [payload.get(k) for k in ("manual","assisted","cost")]
        if not db.task_by_id(tid) or any(type(x) not in (int,float) or not 0<=x<=100000 for x in vals):
            raise HTTPException(400,"请核对实测数值")
        with closing(db.conn()) as c, c:
            c.execute("INSERT OR REPLACE INTO trials VALUES(?,?,?,?,?)", (tid,*vals,str(payload.get("note",""))[:300]))
        return {"ok":True}

    @app.get("/api/studio/{tid}/sample")
    def sample(request:Request,tid:int):
        teacher(request)
        with closing(db.conn()) as c:
            r=c.execute("SELECT i.id,i.no,i.answer,i.point,s.photo FROM items i JOIN v_subs s ON s.id=i.sub_id "
                        "WHERE s.task_id=? AND s.verify!='pending' AND s.status IN ('ok','check') "
                        "AND i.id NOT IN (SELECT item_id FROM audits) "
                        "AND EXISTS(SELECT 1 FROM grade_events e WHERE e.item_id=i.id AND e.stage IN ('初判','单次判读')) "
                        "ORDER BY random() LIMIT 1",(tid,)).fetchone()
        return {"sample":dict(r) if r else None}

    @app.post("/api/studio/{tid}/sample")
    def assess(request:Request,tid:int,payload:dict):
        user=teacher(request)
        if not isinstance(payload.get("correct"),bool):
            raise HTTPException(400,"请先独立判定")
        with closing(db.conn()) as c,c:
            record=c.execute("SELECT e.* FROM grade_events e JOIN items i ON i.id=e.item_id "
                             "JOIN v_subs s ON s.id=e.sid WHERE e.item_id=? AND s.task_id=? AND s.verify!='pending' "
                             "AND stage IN ('初判','复核','单次判读') ORDER BY e.id DESC LIMIT 1",
                             (payload.get("id"),tid)).fetchone()
            if not record or not c.execute("INSERT OR IGNORE INTO audits VALUES(?,?,?,?,?,?)",
                (record["item_id"],record["verdict"],payload["correct"],record["automatic"],user["id"],db.now())).rowcount:
                raise HTTPException(409,"题目不存在或已抽检")
        return {"ok":True,"sid":record["sid"],"match":bool(record["verdict"])==payload["correct"]}

    @app.post("/api/studio/{tid}/lesson")
    def publish(request:Request,tid:int,payload:dict):
        teacher(request)
        task=db.task_by_id(tid)
        people,points=matrix(tid)
        p=next((p for p in points if p["point"]==payload.get("point")),None)
        if not p or not task:
            raise HTTPException(400,"请选择已有定稿记录的考点")
        if payload.get("draft"):
            return suggest(task["subject"],p["point"],p["cause"])
        cards=cards_from(payload.get("cards"))
        if len({x["q"] for x in cards})<5:
            raise HTTPException(400,"请为各层和复测准备不同的题目")
        with closing(db.conn()) as c,c:
            lid=c.execute("INSERT INTO lessons(task_id,point,title,guide,cards,published) VALUES(?,?,?,?,?,?)",
                          (tid,p["point"],task["title"],clean(payload.get("guide"),500),
                           json.dumps(cards,ensure_ascii=False),db.now())).lastrowid
            for student in people:
                cell=student["cells"].get(p["point"])
                if not cell:
                    continue
                w,n=cell["wrong"],cell["total"]
                level=2 if not w else 0 if w*2>=n else 1
                c.execute("INSERT INTO targets(lesson,uid,original,total,level,due) VALUES(?,?,?,?,?,?)",
                          (lid,student["uid"],n-w,n,level,date.today().isoformat()))
        return {"id":lid}

    @app.get("/api/lesson/{lid}")
    def details(request:Request,lid:int):
        teacher(request)
        with closing(db.conn()) as c:
            return lesson_details(c,lid)

    @app.post("/api/lesson/{lid}/paper")
    def paper(request:Request,lid:int,payload:dict):
        teacher(request)
        rows=payload.get("rows")
        if not isinstance(rows,list) or not rows:
            raise HTTPException(400,"请选择已收回的答卷")
        with closing(db.conn()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            for r in rows:
                if not isinstance(r,dict) or type(r.get("correct")) is not bool:
                    raise HTTPException(400,"请核对纸笔结果")
                mark(c,lid,r.get("uid"),r.get("step"),"",r["correct"])
        return {"ok":True}

    @app.post("/api/lesson/{lid}/review")
    def review(request:Request,lid:int,payload:dict):
        actor=teacher(request)
        pid, verdict=payload.get("id"),payload.get("correct")
        if type(pid) is not int or type(verdict) is not bool:
            raise HTTPException(400, "请核对作答与判定")
        with closing(db.conn()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT correct FROM practices WHERE id=? AND lesson=? AND lesson IN (SELECT id FROM v_lessons)", (pid,lid)).fetchone()
            if not row:
                raise HTTPException(404,"无此作答")
            if row["correct"]!=verdict:
                c.execute("INSERT INTO practice_reviews(practice,actor,previous,verdict,at) VALUES(?,?,?,?,?)",
                          (pid,actor["id"],row["correct"],verdict,db.now()))
                c.execute("UPDATE practices SET correct=? WHERE id=?", (verdict,pid))
        return {"ok":True}

    @app.get("/api/growth")
    def growth(request:Request):
        user=need(request,"student")
        if not user:
            raise HTTPException(403,"仅学生可查看")
        out=[]
        today=date.today().isoformat()
        with closing(db.conn()) as c:
            for r in c.execute("SELECT t.*,l.point,l.title,l.guide,l.cards FROM targets t "
                               "JOIN v_lessons l ON t.lesson=l.id WHERE t.uid=? ORDER BY t.step=3,t.due,t.lesson DESC",
                               (user["id"],)):
                row=dict(r)
                cards=json.loads(row.pop("cards"))
                step=row["step"]
                row["history"]=[dict(h) for h in c.execute("SELECT step,correct,at,via FROM practices "
                    "WHERE lesson=? AND uid=? ORDER BY id",(row["lesson"],user["id"]))]
                if step<3 and today>=row["due"]:
                    row["q"]=cards[row["level"] if not step else step+2]["q"]
                out.append(row)
        return {"tasks":out}

    @app.post("/api/growth/{lid}")
    def practice(request:Request,lid:int,payload:dict):
        user=need(request,"student")
        if not user:
            raise HTTPException(403,"请以学生身份作答")
        with closing(db.conn()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            return mark(c,lid,user["id"],payload.get("step"),payload.get("answer"),None)
