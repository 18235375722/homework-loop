"""教师卷面批注。只存矢量笔画，照片保持原样。"""
import hashlib
import json
from contextlib import closing

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import db


def valid_marks(marks):
    if not isinstance(marks, list) or len(marks) > 1200:
        return False
    total = 0
    for stroke in marks:
        if not isinstance(stroke, dict) or set(stroke) != {"color", "width", "points"}:
            return False
        if stroke["color"] not in ("red", "green", "blue") or stroke["width"] not in (3, 6, 10):
            return False
        # Alternating x/y in ten-thousandths of the original width/height.
        points = stroke["points"]
        if not isinstance(points, list) or len(points) < 4 or len(points) % 2:
            return False
        total += len(points)
        if total > 120000 or any(type(n) is not int or not 0 <= n <= 10000 for n in points):
            return False
    return True


def sheet(c, sid, user):
    sub = c.execute("SELECT s.uid,s.photo,t.paper FROM v_subs s JOIN v_tasks t ON t.id=s.task_id "
                    "WHERE s.id=?", (sid,)).fetchone()
    if not sub or (user["role"] != "teacher" and sub["uid"] != user["id"]):
        raise HTTPException(404, "找不到这份作业")
    saved = c.execute("SELECT * FROM sheet_ink WHERE sid=?", (sid,)).fetchone()
    # 文字卷固定首次批注时的题目与作答，日后删题不能让笔迹错位。
    if saved and saved["marks"] != "[]":
        paper = saved["paper"]
    elif sub["photo"]:
        paper = json.dumps({"photo": sub["photo"]})
    else:
        questions = json.loads(sub["paper"] or "[]")
        rows = c.execute("SELECT no,answer FROM v_items WHERE sub_id=? ORDER BY seq", (sid,)).fetchall()
        answers = {str(r["no"]): r["answer"] for r in rows}
        lines = ([[str(i), q, answers.get(str(i))] for i, q in enumerate(questions, 1)]
                 if questions else [[r["no"], "", r["answer"]] for r in rows])
        paper = json.dumps({"lines": lines}, ensure_ascii=False)
    return saved, paper, hashlib.sha256(paper.encode()).hexdigest()


def register(app, need, static):
    @app.get("/ink.js")
    def ink_js():
        return FileResponse(static/"ink.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})

    @app.get("/ink.css")
    def ink_css():
        return FileResponse(static/"ink.css", media_type="text/css", headers={"Cache-Control": "no-store"})

    @app.get("/api/subs/{sid}/ink")
    def read(request: Request, sid: int):
        user = need(request)
        if not user:
            raise HTTPException(401, "请先登录")
        with closing(db.conn()) as c:
            c.execute("BEGIN")
            saved, paper, key = sheet(c, sid, user)
            extra = {}
            if user["role"] == "teacher":
                from . import drafts
                extra["draft"] = drafts.info(c, user["id"], sid, "ink", drafts.ink_base(saved, key))
                paper = extra["draft"].pop("paper", None) or paper
            return JSONResponse({"ok": True, **extra, "rev": saved["rev"] if saved else 0,
                                 "marks": json.loads(saved["marks"]) if saved else [],
                                 "paper": json.loads(paper), "key": key},
                                headers={"Cache-Control": "private, no-store"})

    @app.post("/api/subs/{sid}/ink")
    def write(request: Request, sid: int, payload: dict):
        user = need(request, "teacher")
        if not user:
            raise HTTPException(403, "仅教师可批注")
        marks = payload.get("marks")
        if not valid_marks(marks):
            return JSONResponse({"ok": False, "error": "笔迹格式有误或过多，请减少笔画后重试"}, 400)
        with closing(db.conn()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            saved, paper, key = sheet(c, sid, user)
            rev = saved["rev"] if saved else 0
            if payload.get("rev") != rev or payload.get("key") != key:
                return JSONResponse({"ok": False, "error": "卷面已在别处更新。请先截图保留笔迹，再重新打开"}, 409)
            c.execute("INSERT OR REPLACE INTO sheet_ink(sid,rev,marks,paper,actor,updated) VALUES(?,?,?,?,?,?)",
                      (sid, rev+1, json.dumps(marks, separators=(",", ":")), paper, user["id"], db.now()))
        return {"ok": True, "rev": rev+1}
