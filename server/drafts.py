"""每位教师的评语、卷面草稿独立保存。发布与清除草稿在同一事务内完成。"""
import hashlib
import json
import re
import time
from contextlib import closing

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from . import db, ink


def summary_base(sub):
    text = str(sub["summary_edited"]) + ":" + (sub["summary"] or "")
    return hashlib.sha256(text.encode()).hexdigest()


def ink_base(saved, key):
    return str(saved["rev"] if saved else 0) + ":" + key


def list_for(user):
    with closing(db.conn()) as c:
        return [dict(row) for row in c.execute(
            "SELECT d.sid,d.kind,d.updated,s.task_id,s.name,t.title FROM review_drafts d "
            "JOIN v_subs s ON s.id=d.sid JOIN v_tasks t ON t.id=s.task_id "
            "WHERE d.actor=? AND d.content IS NOT NULL ORDER BY d.updated DESC", (user["id"],))]


def other_rooms(user):
    # 只提示本人的草稿数量，切到对应班级/全科后才能读详情。
    with closing(db.conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT b.id,b.name,count(*) n FROM review_drafts d JOIN subs s ON s.id=d.sid "
            "JOIN tasks t ON t.id=s.task_id JOIN classrooms b ON b.id=t.class_id "
            "WHERE d.actor=? AND d.content IS NOT NULL AND (?='' OR t.subject=?) "
            "AND s.id NOT IN (SELECT id FROM v_subs) GROUP BY b.id",
            (user["id"], user["teaches"], user["teaches"]))]


def lookup(c, actor, sid, kind):
    return c.execute("SELECT * FROM review_drafts WHERE actor=? AND sid=? AND kind=?",
                     (actor, sid, kind)).fetchone()


def info(c, actor, sid, kind, source):
    row = lookup(c, actor, sid, kind)
    result = dict(source=source, version=row["version"] if row else "")
    if row and row["content"] is not None:
        result.update(value=json.loads(row["content"]), outdated=row["base"] != source)
        if kind == "ink":
            result["paper"] = row["paper"]
    return result


def register(app, need, static):
    @app.get("/drafts.js")
    def script():
        return FileResponse(static/"drafts.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})

    @app.post("/api/subs/{sid}/drafts/{kind}")
    def write(request: Request, sid: int, kind: str, payload: dict):
        user = need(request, "teacher")
        if not user:
            raise HTTPException(403, "仅教师可编辑草稿")
        if kind not in ("ink", "summary"):
            raise HTTPException(404, "未知的草稿类型")
        op = payload.get("op", "save")
        value = payload.get("value")
        version = payload.get("version")
        expected = payload.get("expected")
        if (op not in ("save", "discard", "publish") or not isinstance(version, str)
                or not re.fullmatch("[a-f0-9]{32}", version)
                or not isinstance(expected, list) or not 1 <= len(expected) <= 2):
            raise HTTPException(400, "草稿版本无效")
        if op == "save":
            if kind == "ink" and not ink.valid_marks(value):
                raise HTTPException(400, "笔迹过多或格式有误，请减少笔画")
            if kind == "summary" and (not isinstance(value, str) or len(value) > 1000):
                raise HTTPException(400, "评语最多 1000 字")
        actor = user["id"]
        with closing(db.conn()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            sub = c.execute("SELECT summary,summary_edited FROM v_subs WHERE id=?", (sid,)).fetchone()
            if not sub:
                raise HTTPException(404, "找不到这份作业")
            row = lookup(c, actor, sid, kind)
            previous = row["version"] if row else ""
            active = row is not None and row["content"] is not None
            if previous == version and op == "save" and active:
                return {"ok": True, "version": version}
            if previous not in expected or previous == version:
                raise HTTPException(409, "另一页面已修改草稿，请重新打开核对")
            paper = None
            if kind == "ink":
                saved, paper, key = ink.sheet(c, sid, user)
                source = ink_base(saved, key)
                if active:
                    paper = row["paper"]
            else:
                source = summary_base(sub)
            base = row["base"] if active else source
            if op == "save" and payload.get("outdated") is True:
                base = "outdated"
            if op != "discard" and payload.get("source") != source:
                raise HTTPException(409, "学生可见版本已更新，请重新打开核对")
            if op == "publish":
                if not active:
                    raise HTTPException(409, "没有待发布的草稿")
                if base != source and payload.get("replace") is not True:
                    raise HTTPException(409, "其他老师已发布新版本，请确认后再发布")
                if kind == "ink":
                    rev = (saved["rev"] if saved else 0) + 1
                    c.execute("INSERT OR REPLACE INTO sheet_ink(sid,rev,marks,paper,actor,updated) "
                              "VALUES(?,?,?,?,?,?)", (sid, rev, row["content"], paper, actor, db.now()))
                    saved, _, key = ink.sheet(c, sid, user)
                    source = ink_base(saved, key)
                else:
                    text = json.loads(row["content"])
                    c.execute("UPDATE subs SET summary=?,summary_edited=1 WHERE id=?", (text, sid))
                    source = summary_base(dict(summary=text, summary_edited=1))
            # 已发布、已放弃的草稿保留版本号，拦住迟到的自动保存请求。
            content = json.dumps(value, ensure_ascii=False, separators=(",", ":")) if op == "save" else None
            c.execute("INSERT OR REPLACE INTO review_drafts(actor,sid,kind,version,base,content,paper,updated) "
                      "VALUES(?,?,?,?,?,?,?,?)", (actor, sid, kind, version, base, content,
                                                paper if op == "save" else None, time.time()))
        return {"ok": True, "version": version, "source": source}
