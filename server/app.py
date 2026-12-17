"""知芽 · 服务端

启动：python -m server.app  （或双击 启动服务.bat）
学生和老师用浏览器访问同一个地址：http://<这台电脑的IP>:8000

数据存在 server/data/app.db，账号由老师在页面上创建，全班共用。
"""
import html
import json
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import agent, config, db, grader

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
app = FastAPI(title="知芽", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def no_store(request: Request, call_next):
    """页面和接口都不让浏览器缓存：公用设备上退出了就是退出了，
    返回键、后退缓存都不会再带出上一个人的界面。"""
    resp = await call_next(request)
    p = request.url.path
    if p in ("/", "/agent") or p.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
    return resp

db.init()

QUALITY_THRESHOLD = 60      # 低于这个分数不收，转老师
CONF_THRESHOLD = db.REVIEW_CONF   # 定稿置信度低于 60% 的题退回老师核对
BLUR_CONF = 0.3             # 低于这个的当作“看不清”，直接不计分

# 池子里每个模型的中文名，老师端下拉显示用
MODEL_LABELS = {v["name"]: v["label"] for v in agent.MODELS.values()}

grader.load_choice()        # 恢复老师上次选的批改模型


def me(request: Request):
    return db.user_by_session(request.cookies.get("sid", ""))


def need(request: Request, role: str | None = None):
    u = me(request)
    if not u:
        return None
    if role and u["role"] != role:
        return None
    return u


@app.get("/")
def index():
    return FileResponse(STATIC / "app.html", media_type="text/html; charset=utf-8")


@app.get("/agent")
def agent_page():
    """助教版入口（和原网站并存，同一个服务、同一套账号）。"""
    return FileResponse(STATIC / "agent.html", media_type="text/html; charset=utf-8")


@app.get("/api/health")
def health():
    """给服务器监控用：不调模型，只确认进程活着、库能读、配置在。"""
    db_ok = False
    try:
        c = db.conn()
        c.execute("SELECT 1").fetchone()
        c.close()
        db_ok = True
    except Exception:
        pass
    ok = bool(db_ok and config.READY)
    return JSONResponse({
        "ok": ok,
        "db": db_ok,
        "ready": bool(config.READY),
        "models": len(config.MODEL_POOL or []),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, status_code=200 if ok else 503)


@app.get("/api/ai-stats")
def ai_stats(request: Request):
    """老师看板 / 参赛材料用：AI 初判准确率的真实口径（被老师改判的比例）。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    return {"ok": True, **db.ai_stats()}


@app.get("/api/models")
def get_models(request: Request):
    """老师端「批改模型」下拉用：可选列表 + 当前主力。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    return {"ok": True, "current": config.MODEL_POOL[0] if config.MODEL_POOL else "",
            "models": [{"id": m, "label": MODEL_LABELS.get(m, m)} for m in (config.MODEL_POOL or [])]}


@app.post("/api/models")
async def set_model(request: Request):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    body = await request.json()
    m = body.get("model") or ""
    if not grader.set_primary(m):
        return {"ok": False, "error": "这个模型不在池子里"}
    print(f"[批改] 老师手动切换主力模型 -> {m}", flush=True)
    return {"ok": True, "current": m}


@app.post("/api/agent/stream")
async def agent_stream(request: Request):
    """流式对话：边算边推，前端能显示"思路"和查询步骤。"""
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    body = await request.json()
    msgs = body.get("messages") or []
    if not msgs:
        return JSONResponse({"ok": False, "error": "没有内容"}, status_code=400)
    key = body.get("model") or agent.DEFAULT_MODEL

    def gen():
        try:
            for ev in agent.run_stream(u["role"], u["id"], u["name"], msgs, key):
                yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        except agent.AgentError as e:
            yield "data: " + json.dumps({"type": "error", "text": str(e)}, ensure_ascii=False) + "\n\n"
        except Exception as e:
            yield "data: " + json.dumps({"type": "error", "text": f"出错了：{e}"}, ensure_ascii=False) + "\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})


@app.get("/api/agent/config")
def agent_config(request: Request):
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    return {"ok": True, "role": u["role"], "name": u["name"],
            "default": agent.DEFAULT_MODEL,
            "models": [{"key": k, "label": v["label"], "hint": v["hint"], "vision": v["vision"]}
                       for k, v in agent.MODELS.items()]}


@app.post("/api/agent/chat")
async def agent_chat(request: Request):
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    body = await request.json()
    msgs = body.get("messages") or []
    if not msgs:
        return {"ok": False, "error": "没有内容"}
    key = body.get("model") or agent.DEFAULT_MODEL
    try:
        # 对话要调好几次模型，放线程里跑，别卡住整个服务
        res = await run_in_threadpool(agent.run, u["role"], u["id"], u["name"], msgs, key)
        return res
    except agent.AgentError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"出错了：{e}"}


@app.get("/uploads/{name}")
def upload(name: str):
    p = db.UPLOADS / name
    if not p.exists():
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    return FileResponse(p)


# ---------------- 登录 ----------------
@app.post("/api/login")
def login(payload: dict):
    role = "teacher" if payload.get("role") == "teacher" else "student"
    username = (payload.get("username") or "").strip()
    pwd = payload.get("password") or ""
    if not username or not pwd:
        return JSONResponse({"ok": False, "error": "请填写账号和密码"}, status_code=400)

    u = db.login(username, pwd, role)
    if not u:
        return JSONResponse({"ok": False, "error": "账号或密码不正确"}, status_code=401)

    token = db.create_session(u["id"])
    r = JSONResponse({"ok": True, "role": u["role"], "name": u["name"]})
    # 会话级 Cookie：浏览器关掉就失效，不再记 30 天
    r.set_cookie("sid", token, httponly=True, samesite="lax", path="/")
    return r


@app.post("/api/logout")
def logout(request: Request):
    db.drop_session(request.cookies.get("sid", ""))
    r = JSONResponse({"ok": True})
    r.delete_cookie("sid", path="/")
    r.headers["Cache-Control"] = "no-store"
    return r


# ---------------- 页面状态 ----------------
@app.get("/api/state")
def state(request: Request, task_id: int = 0):
    u = me(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    task = db.task_by_id(task_id) if task_id else db.active_task()
    if u["role"] == "student":
        # 学生端：列出全部作业，自己能挑交哪一份
        tasks = db.all_tasks()
        if not task and tasks:
            task = tasks[0]
        subs = db.my_subs(task["id"], u["id"]) if task else []
        return {
            "ok": True, "role": "student", "name": u["name"], "username": u["username"],
            "task": task,
            "tasks": [{k: t[k] for k in ("id", "code", "title", "subject", "deadline")} for t in tasks],
            "subs": [{k: s[k] for k in ("id", "at", "status", "score", "note", "photo", "attempt")} for s in subs],
        }

    tasks = []
    if task:
        c = db.conn()
        tasks = [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()]
        c.close()
    subs = db.list_subs(task["id"]) if task else []
    return {
        "ok": True, "role": "teacher", "name": u["name"], "username": u["username"],
        "task": task,
        "tasks": [{k: t[k] for k in ("id", "code", "title", "subject", "deadline")} for t in tasks],
        "subs": [{k: s[k] for k in ("id", "no", "name", "status", "score", "quality", "at",
                                    "note", "photo", "attempt")} for s in subs],
        "students": [{"username": s["username"], "name": s["name"]} for s in db.students()],
        "models": [{"id": m, "label": MODEL_LABELS.get(m, m)} for m in (config.MODEL_POOL or [])],
        "grade_model": config.MODEL_POOL[0] if config.MODEL_POOL else "",
    }


# ---------------- 作业任务 ----------------
@app.post("/api/tasks")
async def create_task(
    title: str = Form(...),
    subject: str = Form(""),
    deadline: str = Form(""),
    answer_text: str = Form(""),
    answer_photo: UploadFile | None = File(None),
):
    if not title.strip():
        return JSONResponse({"ok": False, "error": "请填写作业标题"}, status_code=400)
    name = ""
    if answer_photo:
        raw = await answer_photo.read()
        if raw:
            name = f"ans-{uuid.uuid4().hex[:10]}.jpg"
            (db.UPLOADS / name).write_bytes(raw)
    tid = db.add_task(title.strip(), subject.strip(), deadline.strip(), answer_text.strip(), name)
    return {"ok": True, "task": db.task_by_id(tid)}


@app.post("/api/tasks/{tid}/use")
def use_task(tid: int):
    """把某个作业设为当前作业（简化处理：把 id 最大的那份当当前作业）。"""
    return {"ok": True}


# ---------------- 账号管理 ----------------
@app.post("/api/students")
async def add_student(request: Request, payload: dict):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    username = (payload.get("username") or "").strip()
    name = (payload.get("name") or "").strip()
    pwd = (payload.get("password") or "123456").strip()
    if not username or not name:
        return JSONResponse({"ok": False, "error": "学号和姓名都要填"}, status_code=400)
    ok, msg = db.add_user("student", username, name, pwd)
    return {"ok": ok, "error": msg}


@app.post("/api/students/bulk")
async def add_students(request: Request, payload: dict):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    text = payload.get("text") or ""
    pwd = (payload.get("password") or "123456").strip()
    made, failed = 0, []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.replace("，", ",").replace("\t", ",").replace(" ", ",").split(",") if p.strip()]
        if len(parts) < 2:
            failed.append(line)
            continue
        no, nm = parts[0], parts[1]
        ok, _ = db.add_user("student", no, nm, pwd)
        if ok:
            made += 1
        else:
            failed.append(f"{no}（已存在）")
    return {"ok": True, "made": made, "failed": failed}


@app.post("/api/students/reset")
async def reset_student(request: Request, payload: dict):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    username = (payload.get("username") or "").strip()
    pwd = (payload.get("password") or "123456").strip()
    ok = db.reset_pwd(username, pwd)
    return {"ok": ok, "error": "" if ok else "账号不存在"}


@app.post("/api/password")
async def change_password(request: Request, payload: dict):
    """登录后自己改密码（公网访问时务必先把默认密码改掉）。"""
    u = me(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    old = payload.get("old") or ""
    new = payload.get("new") or ""
    if len(new.strip()) < 6:
        return JSONResponse({"ok": False, "error": "新密码至少 6 位"}, status_code=400)
    if not db.change_pwd(u["id"], old, new.strip()):
        return JSONResponse({"ok": False, "error": "原密码不对"}, status_code=400)
    return {"ok": True}


def _verdict(kept, blur_n=0):
    """按逐题结果算状态、分数、给老师看的备注。"""
    total = len(kept)
    right = sum(1 for i in kept if i["correct"])
    score = round(right / total * 100) if total else 0
    # 退回老师的只有一种情况：定稿置信度不到 60%
    low = [i["no"] for i in kept if i.get("need_review") or i["confidence"] < CONF_THRESHOLD]
    # 两模型判读不同、但已按高置信度定稿的题：只提示，不退
    split = [i["no"] for i in kept if i.get("disagree") and i["no"] not in low]
    status = "check" if low else "ok"
    parts = []
    if low:
        parts.append(f"第 {'、'.join(low)} 题把握不足六成，请老师核定")
    if split:
        parts.append(f"另有 {len(split)} 题两个模型判读不同，已按把握大的一方定稿")
    if blur_n:
        parts.append(f"另有 {blur_n} 处内容看不清，未计分")
    return status, score, "；".join(parts)


def _grade_job(sid: int, raw: bytes, media_type: str, text: str,
               answer_text: str, ans_photo: bytes | None):
    """后台批改线程：两段式。

    第一段主力模型先判（7~8 秒），结果立刻落库，学生不用等；
    第二段校验模型在后台复核，有分歧再把逐题结论写回来（verify='pending' → ''）。
    """
    try:
        res, ctx = grader.grade_primary(raw or None, media_type, text, answer_text, ans_photo)
    except grader.GraderError as e:
        db.set_sub_result(sid, "error", 0, f"批改失败：{e}", "")
        return
    except Exception as e:                                    # 兜底：别让单份作业把线程弄死
        db.set_sub_result(sid, "error", 0, f"批改异常：{e}", "")
        return

    items = res["items"]
    # 置信度极低（<0.3）的多半是照片边缘残缺、模型硬猜的题：不计分，只如实告诉她
    blur = [i["no"] for i in items if i["confidence"] < BLUR_CONF]
    kept = [i for i in items if i["confidence"] >= BLUR_CONF] or items
    kept_nos = {str(i["no"]) for i in kept}
    status, score, note = _verdict(kept, len(blur))
    db.add_items(sid, kept)
    db.set_sub_result(sid, status, score, note, res["summary"])

    if not ctx.get("verify_model"):
        return
    db.set_verify(sid, "pending")
    try:
        vr = grader.grade_verify(ctx)
    except Exception as e:
        print(f"[批改] 复核异常：{e}", flush=True)
        vr = None
    if not vr:
        db.set_verify(sid, "")
        return
    merged = [it for it in vr["items"] if str(it["no"]) in kept_nos] or vr["items"]
    status, score, note = _verdict(merged, len(blur))
    try:
        db.apply_verify(sid, merged, status, score, note)
    except Exception as e:
        print(f"[批改] 复核结果写回失败：{e}", flush=True)
        db.set_verify(sid, "")


# ---------------- 提交与批改 ----------------
@app.post("/api/submit")
async def submit(
    request: Request,
    photo: UploadFile | None = File(None),
    text: str = Form(""),
    quality: int = Form(100),
    issues: str = Form(""),
    task_id: int = Form(0),          # 学生自己选的那份作业；不传就用最新的
):
    u = need(request, "student")
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    if not task:
        return JSONResponse({"ok": False, "error": "老师还没发布作业"}, status_code=400)
    if not photo and not text.strip():
        return JSONResponse({"ok": False, "error": "请上传照片或填写作答"}, status_code=400)

    photo_name = ""
    raw = b""
    media_type = ""
    if photo:
        raw = await photo.read()
        media_type = photo.content_type or "image/jpeg"
        if len(raw) > 12 * 1024 * 1024:
            return JSONResponse({"ok": False, "error": "照片过大，请重拍"}, status_code=413)
        photo_name = f"{uuid.uuid4().hex[:12]}.jpg"
        (db.UPLOADS / photo_name).write_bytes(raw)

    sid = db.add_sub(task["id"], u["id"], u["username"], u["name"], photo_name, quality, issues)

    # 照片不清楚：不收，直接转老师
    if photo and quality < QUALITY_THRESHOLD:
        db.set_sub_result(sid, "blur", 0, "照片不清晰，已转交老师", "")
        return {"ok": True, "sid": sid, "status": "blur", "sub": db.sub_detail(sid)}

    # 参考答案要在请求里读出来（请求对象出了这个函数就没了）
    ans_photo = None
    if task.get("answer_image"):
        p = db.UPLOADS / task["answer_image"]
        if p.exists():
            ans_photo = p.read_bytes()

    db.set_sub_result(sid, "grading", 0, "批改中", "")
    threading.Thread(
        target=_grade_job,
        args=(sid, raw, media_type, text, task.get("answer_text", ""), ans_photo),
        daemon=True,
    ).start()
    # 立刻返回，学生端开始轮询结果
    return {"ok": True, "sid": sid, "status": "grading", "sub": db.sub_detail(sid)}


@app.post("/api/subs/{sid}/del")
def delete_sub(request: Request, sid: int):
    """老师删除一份提交（学生自己删不了）。删完后面的版本号自动往前补。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    ok = db.del_sub(sid)
    return {"ok": ok, "error": "" if ok else "记录不存在"}


@app.get("/api/subs/{sid}")
def sub_detail(request: Request, sid: int):
    u = me(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    d = db.sub_detail(sid)
    if not d:
        return JSONResponse({"ok": False, "error": "记录不存在"}, status_code=404)
    if u["role"] == "student" and d["uid"] != u["id"]:
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    return {"ok": True, "sub": d}


@app.post("/api/items/{item_id}/fix")
async def fix_item(request: Request, item_id: int, payload: dict):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    sid = db.fix_item(item_id, bool(payload.get("correct")))
    if sid is None:
        return JSONResponse({"ok": False, "error": "题目不存在"}, status_code=404)
    return {"ok": True, "sub": db.sub_detail(sid)}


@app.post("/api/items/{item_id}/del")
async def del_item(request: Request, item_id: int):
    """老师删掉模型多补出来的题（照片边缘残缺那类），分数会自动重算。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    sid = db.del_item(item_id)
    if sid is None:
        return JSONResponse({"ok": False, "error": "题目不存在"}, status_code=404)
    return {"ok": True, "sub": db.sub_detail(sid)}


@app.post("/api/subs/{sid}/notify")
async def notify(request: Request, sid: int):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    db.set_note(sid, "老师已通知重拍，请重新上传")
    return {"ok": True}


@app.post("/api/subs/{sid}/summary")
async def edit_summary(request: Request, sid: int, payload: dict):
    """老师改评语：学生端刷新就能看到改后的版本。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    if not db.set_summary(sid, payload.get("text") or ""):
        return JSONResponse({"ok": False, "error": "这份作业不存在"}, status_code=404)
    return {"ok": True, "sub": db.sub_detail(sid)}


# ---------------- 错题本 ----------------
@app.get("/api/wrongbook")
def wrongbook(request: Request, uid: int = 0):
    """学生只能看自己的；老师可以指定 uid 看某个学生。"""
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    if u["role"] == "student":
        uid = u["id"]
    elif not uid:
        return JSONResponse({"ok": False, "error": "请指定学生"}, status_code=400)
    book = db.wrong_book(uid)
    if book:
        return {"ok": True, "student": book[0]}
    return {"ok": True, "student": {"uid": uid, "no": "", "name": db.name_of(uid),
                                    "subs": 0, "avg": 0, "wrong": 0,
                                    "points": [], "wrongs": []}}


@app.get("/api/class")
def my_class(request: Request):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    return {"ok": True, **db.class_report()}


@app.get("/api/students")
def students_overview(request: Request, task_id: int = 0):
    """老师端「全部学生」：所有学生账号 + 本次作业状态，点进去看各自的作业。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    return {"ok": True, "task_id": task["id"] if task else 0,
            "students": db.student_overview(task["id"] if task else 0)}


@app.get("/api/students/{uid}")
def student_homework(request: Request, uid: int):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    stu = db.student_by_uid(uid)
    if not stu:
        return JSONResponse({"ok": False, "error": "没有这个学生"}, status_code=404)
    return {"ok": True, "student": stu, "subs": db.student_subs(uid)}


@app.post("/api/items/{item_id}/similar")
async def item_similar(request: Request, item_id: int, payload: dict = None):
    """举一反三：围绕这道错题再出 3 道。出过就存下来，不重复花钱。"""
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    it = db.item_by_id(item_id)
    if not it:
        return JSONResponse({"ok": False, "error": "这道题不存在"}, status_code=404)
    if u["role"] == "student" and db.item_owner(item_id) != u["id"]:
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)

    if (payload or {}).get("refresh"):
        db.set_item_similar(item_id, "")
        it = db.item_by_id(item_id)
    if it.get("similar"):
        try:
            return {"ok": True, "items": json.loads(it["similar"]), "cached": True}
        except Exception:
            pass

    try:
        got = grader.make_similar(it)
    except grader.GraderError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)
    db.set_item_similar(item_id, json.dumps(got, ensure_ascii=False))
    return {"ok": True, "items": got, "cached": False}


# ---------------- 错题统计 ----------------
def build_stats(task_id: int):
    raw = [s for s in db.list_subs(task_id) if s["status"] in ("ok", "check")]
    # 同一学生交了多次只算最新那一份，否则平均分和错题率会被重复提交拉偏
    latest = {}
    for s in raw:
        if s["uid"] not in latest or s["attempt"] > latest[s["uid"]]["attempt"]:
            latest[s["uid"]] = s
    subs = list(latest.values())
    buckets = {}
    type_all = {}          # 全班错因汇总：{错因: 次数}
    score_list = []
    for s in subs:
        d = db.sub_detail(s["id"])
        score_list.append(d["score"])
        for it in d["items"]:
            b = buckets.setdefault(
                it["point"] or "综合",
                {"point": it["point"] or "综合", "total": 0, "wrong": 0, "names": [], "types": {}},
            )
            b["total"] += 1
            if not it["correct"]:
                b["wrong"] += 1
                if s["name"] not in b["names"]:
                    b["names"].append(s["name"])
                t = it["error_type"] or "未作答"
                b["types"][t] = b["types"].get(t, 0) + 1
                type_all[t] = type_all.get(t, 0) + 1
    rows = []
    for b in buckets.values():
        if b["wrong"] == 0:
            continue
        main = max(b["types"].items(), key=lambda kv: kv[1])[0]
        rows.append({
            "point": b["point"],
            "total": b["total"],
            "wrong": b["wrong"],
            "rate": round(b["wrong"] / b["total"] * 100, 1),
            "names": b["names"],
            "error_type": main,
        })
    rows.sort(key=lambda r: (-r["rate"], -r["wrong"]))

    # 全班概况：平均分、分数段、错因分布，给老师端和讲评提纲用
    dist = {"90-100": 0, "80-89": 0, "70-79": 0, "60-69": 0, "60以下": 0}
    for sc in score_list:
        if sc >= 90:
            dist["90-100"] += 1
        elif sc >= 80:
            dist["80-89"] += 1
        elif sc >= 70:
            dist["70-79"] += 1
        elif sc >= 60:
            dist["60-69"] += 1
        else:
            dist["60以下"] += 1

    return {
        "count": len(subs),
        "rows": rows[:5],
        "all_rows": rows,
        "avg": round(sum(score_list) / len(score_list), 1) if score_list else 0,
        "best": max(score_list) if score_list else 0,
        "worst": min(score_list) if score_list else 0,
        "dist": dist,
        "types": sorted(type_all.items(), key=lambda kv: -kv[1]),
    }


@app.get("/api/stats")
def stats(request: Request, task_id: int = 0):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    if not task:
        return {"ok": True, "count": 0, "rows": []}
    return {"ok": True, **build_stats(task["id"])}


# ---------------- 讲评提纲 ----------------
def render_handout(task, rows, st):
    """把统计结果渲染成一页可打印的 HTML（老师端「导出讲评提纲」和 iframe 预览共用）。"""
    count = st["count"]
    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<title>讲评提纲</title><style>",
        "body{font-family:'PingFang SC','Microsoft YaHei',sans-serif;max-width:760px;margin:32px auto;padding:0 16px;color:#1a1a1a}",
        "h1{font-size:20px;margin:0 0 4px}",
        ".sub{color:#777;font-size:12px;border-bottom:2px solid #c8102e;padding-bottom:8px;margin-bottom:16px}",
        ".ov{border:1px solid #e6e6e6;border-left:3px solid #c8102e;border-radius:3px;padding:10px 14px;margin-bottom:16px;background:#fcf9f9}",
        ".ov h2{font-size:13px;margin:0 0 6px;color:#c8102e}",
        ".ov p{font-size:12.5px;margin:3px 0;line-height:1.7}",
        ".bars{font-size:12px;color:#444;margin:4px 0 2px}",
        ".q{border:1px solid #e6e6e6;border-radius:4px;padding:10px 12px;margin-bottom:10px;page-break-inside:avoid}",
        ".q h3{font-size:14px;margin:0 0 4px}",
        ".q .r{float:right;color:#c8102e;font-size:12px;font-weight:400}",
        ".q p{font-size:12.5px;margin:3px 0;color:#333}",
        ".q ol{margin:4px 0 0 18px;padding:0;font-size:12.5px}",
        ".foot{margin-top:14px;padding-top:8px;border-top:1px dashed #ddd;color:#999;font-size:11px}",
        "</style></head><body>",
        f"<h1>课堂讲评提纲 · {html.escape(task['title'])}</h1>",
        f"<div class='sub'>{html.escape(task['subject'] or '')}　样本 {count} 份　"
        f"平均分 {st['avg']}　最高 {st['best']}　最低 {st['worst']}　错误率由高到低</div>",
    ]

    # ---- 班级概况（比单个学生的评语更全面：分数分布、错因结构、教学建议）----
    dist_txt = "　".join(f"{k} {v}人" for k, v in st["dist"].items() if v)
    type_txt = "　".join(f"{t} {n}次" for t, n in st["types"][:4]) or "没有明显集中错因"
    if count:
        if st["avg"] >= 85:
            verdict = "整体掌握较好，多数学生能独立完成，个别题目需要补漏。"
        elif st["avg"] >= 70:
            verdict = "整体达到基本要求，但中后段学生存在明显短板，需要分层跟进。"
        else:
            verdict = "整体掌握不牢，多道基础题集中出错，建议先回讲再布置二次练习。"
    else:
        verdict = "还没有可统计的作业。"

    top = rows[0]["point"] if rows else ""
    main_type = st["types"][0][0] if st["types"] else ""
    advice = {
        "概念混淆": "建议用对比表格把相近概念并列讲一遍，再让学生口头复述区别。",
        "计算失误": "建议课前 3 分钟做限时口算/化简小练，强调验算习惯。",
        "审题偏差": "建议讲评时先圈题干关键词，训练“读完再动笔”的审题流程。",
        "步骤缺失": "建议用错例展示扣分点，要求按“已知—求解—结论”写全步骤。",
        "未作答": "建议先排查是不会做还是没时间做，再决定补讲还是补练。",
    }.get(main_type, "建议针对错得最多的题再做一次同类变式练习。")

    parts.append("<div class='ov'><h2>班级概况</h2>")
    parts.append(f"<p><b>分数分布</b>：{dist_txt or '—'}</p>")
    parts.append(f"<p><b>错因结构</b>：{type_txt}</p>")
    parts.append(f"<p><b>整体判断</b>：{html.escape(verdict)}</p>")
    if top:
        parts.append(f"<p><b>讲评重点</b>：优先讲「{html.escape(top)}」，本次错误最集中"
                     f"（{rows[0]['rate']}%，{rows[0]['wrong']}/{rows[0]['total']} 人）。</p>")
    parts.append(f"<p><b>教学建议</b>：{html.escape(advice)}</p>")
    parts.append(f"<p><b>需要个别关注</b>："
                 f"{html.escape('、'.join(dict.fromkeys(n for r in rows for n in r['names']))[:120]) or '暂无'}</p>")
    parts.append("</div>")

    if not rows:
        parts.append("<p>本次作业整体掌握较好，没有明显共性错题。</p>")
    for i, r in enumerate(rows, 1):
        parts.append("<div class='q'>")
        parts.append(
            f"<h3>{i}. {html.escape(r['point'])} "
            f"<span class='r'>错误率 {r['rate']}%（{r['wrong']}/{r['total']} 人）</span></h3>"
        )
        parts.append(
            f"<p>主要错因：{html.escape(r['error_type'])}　涉及：{html.escape('、'.join(r['names'])[:80])}</p>"
        )
        parts.append(f"<p>教学提示：{html.escape(r['tip'])}</p>")
        if r["variants"]:
            parts.append("<p><b>讲评变式题</b></p><ol>")
            for v in r["variants"]:
                parts.append(f"<li>{html.escape(v)}</li>")
            parts.append("</ol>")
        parts.append("</div>")
    parts.append("<div class='foot'>仅统计已批改完成的作业，照片不清晰的作业不计入</div>")
    parts.append("</body></html>")
    return "".join(parts)


@app.get("/api/handout")
def handout(request: Request, task_id: int = 0, force: int = 0):
    if not need(request, "teacher"):
        return HTMLResponse("<p>无权限</p>", status_code=403)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    if not task:
        return HTMLResponse("<p>还没有作业</p>", status_code=400)

    st = build_stats(task["id"])
    cached, cached_n = db.get_handout(task["id"])
    # 「班级概况」是后加的板块，老缓存里没有这一块，命中老缓存就重新生成
    if cached and not force and cached_n == st["count"] and "班级概况" in cached:
        return HTMLResponse(cached)

    rows = grader.make_handout(st["rows"])
    out = render_handout(task, rows, st)
    db.set_handout(task["id"], out, st["count"])
    return HTMLResponse(out)


if __name__ == "__main__":
    import os
    import socket
    import sys
    import threading
    import time
    import webbrowser

    import uvicorn

    PORT = 8000

    # 端口被占用就直接说明，不要弹一堆红字
    probe = socket.socket()
    try:
        probe.bind(("0.0.0.0", PORT))
    except OSError:
        print(f"\n端口 {PORT} 已经被占用。")
        print("可能已经开着一个服务窗口，先关掉它；或者重启电脑后再试。")
        input("\n按回车退出…")
        sys.exit(1)
    finally:
        probe.close()

    ips = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass

    print("=" * 46)
    print("  知芽 已启动")
    print(f"  本机访问：http://127.0.0.1:{PORT}")
    for ip in ips:
        print(f"  学生访问：http://{ip}:{PORT}")
    pool = config.MODEL_POOL or [config.MODEL]
    print(f"  批改模型：{pool[0] if config.READY else '未配置（看 README 第 3 节）'}"
          + (f"（备用 {len(pool) - 1} 个，额度用完自动换）" if len(pool) > 1 else ""))
    print("=" * 46)
    print("这个窗口别关，关了服务就停了。按 Ctrl+C 退出。\n")

    if os.environ.get("OPEN_BROWSER") == "1":
        def _later():
            for _ in range(60):
                time.sleep(0.5)
                try:
                    with socket.create_connection(("127.0.0.1", PORT), timeout=1):
                        break
                except OSError:
                    continue
            webbrowser.open(f"http://127.0.0.1:{PORT}")

        threading.Thread(target=_later, daemon=True).start()

    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
