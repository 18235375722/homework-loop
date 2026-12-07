"""FastAPI 应用入口：路由层。

分层：main.py（路由）→ services/pipeline.py（业务流水线）
      → services/quality.py + grading.py（可替换的外部能力）
学生端 / 教师端共用同一套接口，靠 status + released 控制可见性。
"""

import json
import os
import random
import string
from datetime import datetime
from typing import Optional

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import config, db
from .services import aggregate, exporter, pipeline

FRONTEND_DIR = os.path.join(config.BASE_DIR, "frontend")

# StaticFiles 在注册时就会检查目录是否存在，所以先建好 data/uploads
db.ensure_dirs()
db.init_db()

app = FastAPI(title="班级作业拍照初批与弱点提炼工具", version="0.1.0")


@app.on_event("startup")
def _startup() -> None:
    db.init_db()
    db.ensure_dirs()


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _new_code(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def _task_by_code(code: str) -> dict:
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE code = ?", (code.upper(),)).fetchone()
    if not row:
        raise HTTPException(404, "提交码不存在，请向老师确认")
    return dict(row)


def _task_stats(task_id: int) -> dict:
    with db.get_conn() as conn:
        rows = conn.execute(
            """SELECT status, released, count(*) AS n FROM submissions
               WHERE task_id = ? GROUP BY status, released""",
            (task_id,),
        ).fetchall()
        total = conn.execute(
            "SELECT count(*) AS n FROM submissions WHERE task_id = ?", (task_id,)
        ).fetchone()["n"]

    stats = {"total": total, "passed": 0, "low_confidence": 0, "unrecognizable": 0, "released": 0}
    for r in rows:
        stats[r["status"]] = stats.get(r["status"], 0) + r["n"]
        if r["released"]:
            stats["released"] += r["n"]
    # 低可信度区里还没人复核的条数（教师端待办量）
    with db.get_conn() as conn:
        stats["pending_review"] = conn.execute(
            """SELECT count(*) AS n FROM submissions
               WHERE task_id = ? AND status = 'low_confidence' AND review_status = 'pending'""",
            (task_id,),
        ).fetchone()["n"]
    return stats


# ---------------------------------------------------------------------------
# 1. 作业任务
# ---------------------------------------------------------------------------
@app.post("/api/tasks")
def create_task(payload: dict = Body(...)):
    title = (payload.get("title") or "").strip()
    if not title:
        raise HTTPException(400, "任务标题不能为空")

    code = _new_code()
    with db.get_conn() as conn:
        while conn.execute("SELECT 1 FROM tasks WHERE code = ?", (code,)).fetchone():
            code = _new_code()
        cur = conn.execute(
            """INSERT INTO tasks (code, title, subject, deadline, question_count, created_at)
               VALUES (?,?,?,?,?,?)""",
            (
                code, title, payload.get("subject", ""), payload.get("deadline", ""),
                int(payload.get("question_count", 8)),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        task_id = cur.lastrowid
    return {"id": task_id, "code": code, "title": title}


@app.get("/api/tasks")
def list_tasks():
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        t = dict(r)
        t["stats"] = _task_stats(t["id"])
        out.append(t)
    return out


@app.get("/api/tasks/{code}")
def get_task(code: str):
    task = _task_by_code(code)
    task["stats"] = _task_stats(task["id"])
    return task


# ---------------------------------------------------------------------------
# 2. 提交（学生端 / 教师代传）
# ---------------------------------------------------------------------------
@app.post("/api/tasks/{code}/submit")
async def submit(
    code: str,
    student_name: str = Form(...),
    student_no: str = Form(...),
    text_answer: str = Form(""),
    photo: Optional[UploadFile] = File(None),
):
    """学生端提交：照片或文字作答，二者至少一个。"""
    task = _task_by_code(code)
    image_bytes = await photo.read() if photo else None
    if not image_bytes and not text_answer.strip():
        raise HTTPException(400, "请上传作业照片或填写文字作答")

    result = pipeline.ingest(
        task_id=task["id"],
        student_name=student_name.strip(),
        student_no=student_no.strip(),
        source="student",
        image_bytes=image_bytes,
        filename=photo.filename if photo else "",
        text_answer=text_answer.strip(),
    )
    return result


@app.post("/api/tasks/{code}/teacher-upload")
async def teacher_upload(
    code: str,
    photos: list[UploadFile] = File(...),
    manifest: str = Form("[]"),
):
    """教师批量代传。manifest 与 photos 按下标一一对应：[{"no","name"}, ...]。"""
    task = _task_by_code(code)
    try:
        metas = json.loads(manifest or "[]")
    except json.JSONDecodeError:
        raise HTTPException(400, "manifest 不是合法 JSON")

    results = []
    for idx, photo in enumerate(photos):
        meta = metas[idx] if idx < len(metas) else {}
        results.append(
            pipeline.ingest(
                task_id=task["id"],
                student_name=(meta.get("name") or f"待认领同学{idx + 1}"),
                student_no=(meta.get("no") or f"T{idx + 1:02d}"),
                source="teacher",
                image_bytes=await photo.read(),
                filename=photo.filename,
            )
        )
    return {"count": len(results), "results": results}


# ---------------------------------------------------------------------------
# 3. 教师端列表 / 详情
# ---------------------------------------------------------------------------
@app.get("/api/tasks/{code}/submissions")
def list_submissions(code: str, status: Optional[str] = Query(None)):
    task = _task_by_code(code)
    sql = "SELECT * FROM submissions WHERE task_id = ?"
    args: list = [task["id"]]
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY id ASC"

    with db.get_conn() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [db.row_to_submission(r) for r in rows]


@app.get("/api/submissions/{submission_id}")
def get_submission(submission_id: int):
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if not row:
        raise HTTPException(404, "提交记录不存在")
    return db.row_to_submission(row, detail=True)


# ---------------------------------------------------------------------------
# 4. 复核与释放
# ---------------------------------------------------------------------------
@app.post("/api/submissions/{submission_id}/review")
def review(submission_id: int, payload: dict = Body(...)):
    corrections = payload.get("corrections", [])
    action = payload.get("action", "confirm")
    try:
        return pipeline.review_submission(submission_id, corrections, action)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/tasks/{code}/release")
def release(code: str):
    task = _task_by_code(code)
    result = pipeline.release_task(task["id"])
    return {**result, "stats": _task_stats(task["id"])}


@app.get("/api/tasks/{code}/feedbacks")
def list_feedbacks(code: str):
    """教师修正记录，用于校准阈值和提示词。"""
    task = _task_by_code(code)
    with db.get_conn() as conn:
        rows = conn.execute(
            """SELECT f.*, s.student_name, s.student_no
               FROM feedbacks f JOIN submissions s ON s.id = f.submission_id
               WHERE f.task_id = ? ORDER BY f.id DESC""",
            (task["id"],),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 5. 班级共性弱点 + 导出
# ---------------------------------------------------------------------------
@app.get("/api/tasks/{code}/insights")
def insights(code: str):
    task = _task_by_code(code)
    return aggregate.build_insights(task["id"])


@app.get("/api/tasks/{code}/handout")
def handout(code: str):
    """一页可打印的讲评提纲（直接返回 HTML，浏览器打开即可打印/存 PDF）。"""
    task = _task_by_code(code)
    data = aggregate.build_insights(task["id"])
    return HTMLResponse(exporter.render_handout(task, data))


# ---------------------------------------------------------------------------
# 6. 学生端查看结果（只有 released=1 才可见）
# ---------------------------------------------------------------------------
@app.get("/api/tasks/{code}/my-result")
def my_result(code: str, student_no: str = Query(...), student_name: str = Query("")):
    task = _task_by_code(code)
    with db.get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM submissions
               WHERE task_id = ? AND student_no = ? AND released = 1
               ORDER BY id DESC""",
            (task["id"], student_no),
        ).fetchall()
        pending = conn.execute(
            "SELECT count(*) AS n FROM submissions WHERE task_id = ? AND student_no = ? AND released = 0",
            (task["id"], student_no),
        ).fetchone()["n"]

    if not rows:
        return {"released": False, "pending": pending, "submissions": []}
    return {"released": True, "pending": pending,
            "submissions": [db.row_to_submission(r, detail=True) for r in rows]}


# ---------------------------------------------------------------------------
# 前端静态页面（放在最后注册，避免抢占 /api 路由）
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/student")
def student_page():
    return FileResponse(os.path.join(FRONTEND_DIR, "student.html"))


@app.get("/teacher")
def teacher_page():
    return FileResponse(os.path.join(FRONTEND_DIR, "teacher.html"))


app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
