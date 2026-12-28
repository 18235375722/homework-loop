"""知芽 · 服务端

启动：python -m server.app  （或双击 启动服务.bat）
学生和老师用浏览器访问同一个地址：http://<这台电脑的IP>:8000

数据存在 server/data/app.db，账号由老师在页面上创建，全班共用。
"""
import html
import hashlib
import re
import secrets
from contextlib import closing
from .equivalence import guard
import json
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from PIL import Image
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import agent, config, db, grader, studio, previews, ink, drafts, mentor

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
app = FastAPI(title="知芽", docs_url=None, redoc_url=None, lifespan=mentor.lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class TextCompression(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        # 保留助教的流式传输，跳过已压缩的图片。
        if scope.get("path","").startswith(("/uploads/", "/api/agent/stream")):
            return await self.app(scope, receive, send)
        return await super().__call__(scope, receive, send)


app.add_middleware(TextCompression, minimum_size=1024, compresslevel=4)


def tab_key(token):
    # 独立校验标签页和 HttpOnly Cookie，避免另一账号登录后旧页面误用新身份。
    return hashlib.sha256(("zhiya-tab:" + token).encode()).hexdigest()


@app.middleware("http")
async def no_store(request: Request, call_next):
    """页面和接口都不让浏览器缓存：公用设备上退出了就是退出了，
    返回键、后退缓存都不会再带出上一个人的界面。"""
    sid = request.cookies.get("sid")
    path = request.url.path
    if path.startswith(("/api/", "/uploads/")) and path not in ("/api/login", "/api/register", "/api/health"):
        supplied = request.headers.get("x-zhiya-tab", "")
        if supplied or (sid and sid.startswith("tab-")):
            if not sid or not secrets.compare_digest(supplied.encode(), tab_key(sid).encode()):
                return JSONResponse({"ok": False, "error": "请重新登录"}, status_code=401,
                                    headers={"Cache-Control": "no-store"})
    user = await run_in_threadpool(db.user_by_session, sid) if sid and request.url.path.startswith(("/api/","/uploads/")) else None
    request.state.account = user
    room, subject = 1, ""
    if user:
        if user["role"]=="teacher":
            room = user["selected_class"]
            subject = user["teaches"] or user["selected_subject"]
        else:
            room = user["class_id"]
    token = db.scope.set((room,subject))
    try:
        resp = await call_next(request)
    finally:
        db.scope.reset(token)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    p = request.url.path
    if p in ("/", "/agent") or p.startswith(("/api/", "/uploads/")):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
    return resp

db.init()

QUALITY_THRESHOLD = 60      # 低于这个分数不收，转老师
CONF_THRESHOLD = db.REVIEW_CONF   # 定稿置信度低于 60% 的题退回老师核对
BLUR_CONF = 0.3             # 看不清的题保留，等待老师核定

# 池子里每个模型的中文名，老师端下拉显示用
MODEL_LABELS = {v["name"]: v["label"] for v in agent.MODELS.values()}

grader.load_choice()        # 恢复老师上次选的批改模型


def me(request: Request):
    return request.state.account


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


@app.get("/tab.js")
def tab_script():
    return FileResponse(STATIC / "tab.js", media_type="text/javascript", headers={"Cache-Control":"no-store"})


@app.get("/zhiya.svg")
def brand_mark():
    return FileResponse(STATIC / "zhiya.svg", media_type="image/svg+xml", headers={"Cache-Control":"no-cache"})


@app.get("/ui.css")
def ui_styles():
    return FileResponse(STATIC / "ui.css", media_type="text/css", headers={"Cache-Control":"no-store"})


@app.get("/ui.js")
def ui_components():
    return FileResponse(STATIC / "ui.js", media_type="text/javascript", headers={"Cache-Control":"no-store"})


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
    """老师看板 / 参赛材料用：核定题中曾改判的比例，不代表全体准确率。"""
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
    if not manager(request) or me(request)["private_owner"] is not None:
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    body = await request.json()
    m = body.get("model") or ""
    if not grader.set_primary(m):
        return {"ok": False, "error": "该批改方式不可用"}
    print(f"[批改] 老师手动切换主力模型 -> {m}", flush=True)
    return {"ok": True, "current": m}


@app.post("/api/agent/stream")
async def agent_stream(request: Request):
    """流式对话：边算边推，前端能显示"思路"和查询步骤。"""
    u = need(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    body = await request.json()
    if "view" in body and body["view"] != [u["id"], *db.scope.get()]:
        return JSONResponse({"ok": False, "error": "账号、班级或学科已切换，请刷新小助教"}, status_code=409)
    msgs = body.get("messages") or []
    if not msgs:
        return JSONResponse({"ok": False, "error": "没有内容"}, status_code=400)
    key = body.get("model") or agent.DEFAULT_MODEL

    def gen():
        try:
            for ev in agent.run_stream(u["role"], u["id"], u["name"], msgs, key, task_id=body.get("task_id")):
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
    return {"ok": True, "role": u["role"], "name": u["name"], "uid": u["id"],
            "default": agent.DEFAULT_MODEL, "view":[u["id"], *db.scope.get()],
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
def upload(request: Request, name: str, size: str = ""):
    u = need(request)
    if not u or Path(name).name != name or name in (".", ".."):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    if u["role"] == "teacher":
        with closing(db.conn()) as c:
            if not c.execute("SELECT 1 FROM v_subs WHERE photo=? UNION ALL SELECT 1 FROM v_tasks WHERE answer_image=?", (name,name)).fetchone():
                return JSONResponse({"ok":False,"error":"无权限"},status_code=403)
    else:
        c = db.conn()
        own = c.execute("SELECT 1 FROM subs WHERE photo=? AND uid=?", (name, u["id"])).fetchone()
        c.close()
        if not own:
            return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    p = db.UPLOADS / name
    if not p.is_file():
        return JSONResponse({"ok": False, "error": "文件不存在"}, status_code=404)
    if size in previews.SIZES:
        try:
            return Response(previews.preview(p, size), media_type="image/jpeg")
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            # 老卷面格式不支持预览时仍可查看原图。
            pass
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

    return signed_in(u, payload)


def signed_in(u, payload):
    web = payload.get("client") == "tab"
    token = db.create_session(u["id"], tab_bound=web)
    result = {"ok": True, "role": u["role"], "name": u["name"]}
    if web:
        result["tab"] = tab_key(token)
    r = JSONResponse(result)
    # 会话级 Cookie：浏览器关掉就失效，不再记 30 天
    r.set_cookie("sid", token, httponly=True, samesite="lax", path="/")
    return r


_signup_lock = threading.Lock()
_signup_recent = []


@app.post("/api/register")
def register_head(request: Request, payload: dict):
    def error(message, code=400):
        return JSONResponse({"ok":False,"error":message},status_code=code)
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return error("请从知芽登录页注册",403)
    fields = ("username","name","classroom","password")
    if not all(isinstance(payload.get(k),str) for k in fields):
        return error("请填写所有信息")
    username,name,classroom,password = (payload[k].strip() for k in fields)
    if not re.fullmatch(r"[a-zA-Z0-9_]{4,32}",username):
        return error("账号需为 4 至 32 位字母、数字或下划线")
    if not (1<=len(name)<=24 and 1<=len(classroom)<=40 and (name+classroom).isprintable()
            and not re.search(r'[<>]',name+classroom)):
        return error("请检查姓名和班级名称")
    if len(password)<10 or len(password)>128 or password!=payload["password"]:
        return error("密码须为 10 至 128 位，首尾不能包含空格")
    # 限制并发密集注册。仅短暂记录连接来源，不信任客户端提供的转发头。
    host = request.client.host if request.client else ""
    with _signup_lock:
        now = time.monotonic()
        _signup_recent[:] = [(t,h) for t,h in _signup_recent if now-t<60]
        if len(_signup_recent)>=40 or sum(h==host for t,h in _signup_recent)>=12:
            return error("注册过于频繁，请稍后再试",429)
        _signup_recent.append((now,host))
    try:
        account = db.register_head(username,name,password,classroom)
    except OverflowError:
        return error("当前注册人数较多，请稍后再试",429)
    if not account:
        return error("该账号已被使用，请更换账号",409)
    return signed_in(account,payload)


@app.post("/api/logout")
def logout(request: Request):
    db.drop_session(request.cookies.get("sid", ""))
    r = JSONResponse({"ok": True})
    r.delete_cookie("sid", path="/")
    r.headers["Cache-Control"] = "no-store"
    return r


# ---------------- 页面状态 ----------------
def manager(request):
    u = need(request, "teacher")
    return u and not u["teaches"]


@app.post("/api/room")
def choose_room(request: Request, payload: dict):
    teacher = need(request, "teacher")
    if not teacher:
        return JSONResponse({"ok":False,"error":"仅教师可切换"}, status_code=403)
    room = payload.get("room")
    subject = payload.get("subject") or ""
    if teacher["teaches"] and subject and teacher["teaches"] != subject:
        return JSONResponse({"ok":False,"error":"仅可查看任教学科"},status_code=403)
    with closing(db.conn()) as c,c:
        if type(room) is not int or room not in {r["id"] for r in db.teacher_rooms(c,teacher)}:
            return JSONResponse({"ok":False,"error":"无权访问该班级"},status_code=403)
        if not isinstance(subject,str) or len(subject)>80:
            return {"ok":False,"error":"请选择学科"}
        c.execute("UPDATE sessions SET selected_class=?,selected_subject=? WHERE token=?",
                  (room, teacher["teaches"] or subject,request.cookies.get("sid")))
    return {"ok":True}


def teaching_view(u):
    room, subject = db.scope.get()
    with closing(db.conn()) as c:
        name = c.execute("SELECT name FROM classrooms WHERE id=?", (room,)).fetchone()[0]
        info = dict(room=room,roomName=name,subject=subject)
        if u["role"] == "teacher":
            info.update(classes=[dict(r) for r in db.teacher_rooms(c,u)],
                        admin=not u["teaches"])
            if not u["teaches"]:
                rooms = [r["id"] for r in info["classes"]]
                marks = ",".join("?" for _ in rooms)
                info["teachers"]=[dict(r) for r in c.execute(f"""
                    SELECT name,username,teaches FROM users WHERE role='teacher'
                    AND teaches!='' AND class_id IN ({marks}) ORDER BY id""", rooms)]
                info["subjects"]=sorted({r[0] for r in c.execute(
                    "SELECT subject FROM tasks WHERE class_id=? AND subject!=''", (room,))}
                    | {t["teaches"] for t in info["teachers"]})
    return info


@app.post("/api/teachers")
def new_teacher(request:Request,payload:dict):
    if not manager(request):
        return JSONResponse({"ok":False,"error":"仅管理教师可操作"},status_code=403)
    username,name,subject,pwd=(str(payload.get(k) or "").strip() for k in ("username","name","subject","password"))
    if not all((username,name,subject)) or max(map(len,(username,name,subject)))>40 or len(pwd)<10:
        return {"ok":False,"error":"请填写账号、姓名、任教学科及至少 10 位的独立密码"}
    ok,error=db.add_user("teacher",username,name,pwd,subject)
    return {"ok":ok,"error":error}


@app.get("/api/state")
def state(request: Request, task_id: int = 0):
    u = me(request)
    if not u:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)

    task = db.task_by_id(task_id) if task_id else db.active_task()
    if task_id and not task:
        return JSONResponse({"ok":False,"error":"此作业不在当前班级或学科"},status_code=404)
    if u["role"] == "student":
        # 学生端：列出全部作业，自己能挑交哪一份
        tasks = db.all_tasks()
        if not task and tasks:
            task = tasks[0]
        subs = db.my_subs(task["id"], u["id"]) if task else []
        return {
            "ok": True, "view":teaching_view(u), "role": "student", "name": u["name"], "username": u["username"],
            "task": {k: task[k] for k in ("id", "code", "title", "subject", "deadline")} if task else None,
            "tasks": [{k: t[k] for k in ("id", "code", "title", "subject", "deadline")} for t in tasks],
            "subs": [{k: s[k] for k in ("id", "at", "status", "score", "note", "photo", "attempt", "verify", "bounds", "has_ink")} for s in subs],
        }

    tasks = []
    if task:
        c = db.conn()
        tasks = [dict(r) for r in c.execute("SELECT * FROM v_tasks ORDER BY id DESC").fetchall()]
        c.close()
    subs = db.list_subs(task["id"]) if task else []
    return {
        "ok": True, "view":teaching_view(u), "role": "teacher", "name": u["name"], "username": u["username"],
        "teacherId": u["id"], "drafts": drafts.list_for(u), "draftRooms": drafts.other_rooms(u),
        "task": {k: v for k, v in task.items() if k != "handout_html"} if task else None,
        "tasks": [{k: t[k] for k in ("id", "code", "title", "subject", "deadline")} for t in tasks],
        "subs": [{k: s[k] for k in ("id", "no", "name", "status", "score", "quality", "at",
                                    "note", "photo", "attempt", "verify", "bounds")} for s in subs],
        "students": [{"uid": s["id"], "username": s["username"], "name": s["name"]} for s in db.students()],
        "models": [{"id": m, "label": MODEL_LABELS.get(m, m)} for m in (config.MODEL_POOL or [])
                   if not u["teaches"] and u["private_owner"] is None],
        "grade_model": config.MODEL_POOL[0] if config.MODEL_POOL else "",
    }


# ---------------- 作业任务 ----------------
@app.post("/api/tasks")
async def create_task(
    request: Request,
    title: str = Form(...),
    subject: str = Form(""),
    deadline: str = Form(""),
    answer_text: str = Form(""),
    answer_photo: UploadFile | None = File(None),
):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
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
    if not manager(request):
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
    if not manager(request):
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
        ok, _ = await run_in_threadpool(db.add_user, "student", no, nm, pwd)
        if ok:
            made += 1
        else:
            failed.append(f"{no}（已存在）")
    return {"ok": True, "made": made, "failed": failed}


@app.post("/api/students/reset")
async def reset_student(request: Request, payload: dict):
    if not manager(request):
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
    if not db.change_pwd(u["id"], old, new.strip(), request.cookies.get("sid")):
        return JSONResponse({"ok": False, "error": "原密码不对"}, status_code=400)
    return {"ok": True}


def _verdict(items):
    pending = [i for i in items if i.get("need_review") or i["confidence"] < CONF_THRESHOLD]
    right = sum(1 for i in items if i["correct"] and i not in pending)
    score = round(right / len(items) * 100) if items else 0
    note = f"有 {len(pending)} 题需要核定" if pending else ""
    return ("check" if pending else "ok"), score, note


def _grade_job(sid, raw, media_type, text, answer_text, ans_photo, subject="", submitted=None):
    start = submitted or time.time()
    res, ctx = grader.grade_primary(raw or None, media_type, text, answer_text, ans_photo)
    items = [dict(item) for item in res["items"]]
    expected = bool(ctx.get("verify_model"))
    guard(items, subject)
    unclear = {i["no"] for i in items if i["confidence"] < BLUR_CONF or "字迹" in i.get("reason", "")}
    status, score, note = _verdict(items)
    db.save_initial(sid, items, status, score, note, res["summary"], expected, round(time.time()-start, 2))
    if not expected:
        return
    try:
        vr = grader.grade_verify(ctx)
        if not vr:
            db.verify_failed(sid)
            return
        merged = vr["items"]
        for it in merged:
            if it["no"] in unclear:
                it.update(need_review=1, reason="初判字迹不清，请核对原卷")
        guard(merged, subject)
        db.apply_verify(sid, merged, *_verdict(merged))
    except Exception:
        db.verify_failed(sid)


# 单进程、两条工作线程。队列只保存路径关联与文字，不在内存中囤积照片。
_workers = 0
_lock = threading.Lock()


def _drain():
    global _workers
    try:
        while True:
            with _lock, closing(db.conn()) as c, c:
                job = c.execute("SELECT g.*,s.task_id,s.photo FROM grade_jobs g JOIN subs s ON s.id=g.sid "
                                "WHERE g.state='waiting' ORDER BY g.sid LIMIT 1").fetchone()
                if not job:
                    _workers -= 1
                    return
                sid = job["sid"]
                c.execute("UPDATE grade_jobs SET state='running',started=? WHERE sid=?", (time.time(), sid))
            try:
                # 两个班共用服务队列，按已验证的提交记录取题，不能继承触发线程的教师视图。
                with closing(db.conn()) as reader:
                    task = reader.execute("SELECT * FROM tasks WHERE id=?", (job["task_id"],)).fetchone()
                raw = (db.UPLOADS / job["photo"]).read_bytes() if job["photo"] else b""
                key = db.UPLOADS / (task["answer_image"] or "")
                _grade_job(sid, raw, job["media"], job["body"], task["answer_text"],
                           key.read_bytes() if key.is_file() else None, task["subject"], job["created"])
            except Exception as exc:
                print("[批改异常]", sid, type(exc).__name__, flush=True)
                with closing(db.conn()) as c, c:
                    sub = c.execute("SELECT status FROM subs WHERE id=?", (sid,)).fetchone()
                    if sub and sub[0] == "grading" and job["retries"] < 1:
                        c.execute("UPDATE grade_jobs SET state='waiting',retries=retries+1 WHERE sid=?", (sid,))
                        continue
                    c.execute("UPDATE subs SET status='error',note='批改失败，请重试' WHERE id=? AND status='grading'", (sid,))
                if sub and sub[0] != 'grading':
                    db.verify_failed(sid)
            with closing(db.conn()) as c, c:
                c.execute("DELETE FROM grade_jobs WHERE sid=?", (sid,))
    except Exception:
        with _lock:
            _workers -= 1
        raise


def _kick():
    global _workers
    with _lock, closing(db.conn()) as c:
        n = c.execute("SELECT count(*) FROM grade_jobs WHERE state='waiting'").fetchone()[0]
        for _ in range(min(n, 2-_workers)):
            _workers += 1
            threading.Thread(target=_drain, daemon=True).start()


_kick()


@app.post("/api/submit")
async def submit(request: Request, photo: UploadFile | None = File(None), text: str = Form(""),
                 quality: int = Form(100), issues: str = Form(""), task_id: int = Form(0),
                 student_id: int = Form(0)):
    user = need(request)
    if not user:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    if user["role"] == "teacher":
        student = db.student_by_uid(student_id)
        if not student:
            return {"ok": False, "error": "请选择学生"}
        user = dict(id=student_id, username=student["no"], name=student["name"])
    elif student_id:
        return JSONResponse({"ok": False, "error": "仅教师可代交"}, status_code=403)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    if not task or (not photo and not text.strip()):
        return {"ok": False, "error": "请选择作业并提供照片或文字"}
    photo_name, media = "", ""
    if photo:
        raw = await photo.read(12*1024*1024+1)
        if not raw or len(raw) > 12*1024*1024 or quality < QUALITY_THRESHOLD:
            return {"ok": False, "error": "请使用清晰且不超过 12 MB 的照片"}
        if raw.startswith(b"\xff\xd8\xff"):
            media = "image/jpeg"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            media = "image/png"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            media = "image/webp"
        else:
            return {"ok": False, "error": "仅支持 JPG、PNG 和 WebP 图片"}
        photo_name = uuid.uuid4().hex + "." + media.split("/")[1]
    with closing(db.conn()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        queue = c.execute("SELECT count(*) FROM grade_jobs").fetchone()[0]
        if queue >= 100:
            return {"ok": False, "error": "队列已满，请稍后重试"}
        if photo_name:
            (db.UPLOADS / photo_name).write_bytes(raw)
        sid = c.execute("INSERT INTO subs(task_id,uid,no,name,photo,quality,issues,status,note,at) "
                        "VALUES(?,?,?,?,?,?,?,'grading','排队批改',?)",
                        (task["id"],user["id"],user["username"],user["name"],photo_name,quality,issues[:200],db.now())).lastrowid
        c.execute("INSERT INTO grade_jobs(sid,body,media,state,created) VALUES(?,?,?,'waiting',?)",
                  (sid,text[:3000],media,time.time()))
    _kick()
    detail = db.sub_detail(sid)
    if detail and not student_id:
        _hide_pending(detail)
    return {"ok": True, "sid": sid, "status": "grading", "sub": detail, "ahead": queue}


def _hide_pending(sub):
    if sub["status"] == "check" and not sub.get("summary_edited"):
        sub["summary"] = ""
    for i in sub["items"]:
        if not i["fixed"] and (i["need_review"] or i["conf"] < CONF_THRESHOLD):
            i.update(correct=None, correct_answer="待核定", error_type="", analysis="", reason="", math_check="")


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
    paper = db.task_by_id(d["task_id"]).get("paper")
    if paper:
        d["questions"] = json.loads(paper)
    if u["role"] == "student":
        _hide_pending(d)
    if u["role"] == "teacher":
        with closing(db.conn()) as c:
            d["draft"] = drafts.info(c, u["id"], sid, "summary", drafts.summary_base(d))
            d["hasInkDraft"] = bool(c.execute(
                "SELECT 1 FROM review_drafts WHERE actor=? AND sid=? AND kind='ink' AND content IS NOT NULL",
                (u["id"], sid)).fetchone())
            d["events"] = [dict(e) for e in c.execute("SELECT * FROM grade_events WHERE sid=? ORDER BY id", (sid,))]
    return {"ok": True, "sub": d}


@app.post("/api/items/{item_id}/fix")
def fix_item(request: Request, item_id: int, payload: dict):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    sid = db.fix_item(item_id, bool(payload.get("correct")), me(request)["id"])
    if sid is None:
        return JSONResponse({"ok": False, "error": "题目不存在"}, status_code=404)
    return sub_detail(request, sid)


@app.post("/api/items/{item_id}/del")
def del_item(request: Request, item_id: int):
    """老师删掉模型多补出来的题（照片边缘残缺那类），分数会自动重算。"""
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    sid = db.del_item(item_id)
    if sid is None:
        return JSONResponse({"ok": False, "error": "题目不存在"}, status_code=404)
    return sub_detail(request, sid)


@app.post("/api/subs/{sid}/notify")
async def notify(request: Request, sid: int):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    if not db.sub_detail(sid):
        return JSONResponse({"ok":False,"error":"记录不存在"},status_code=404)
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
    if not db.student_by_uid(uid):
        return JSONResponse({"ok":False,"error":"没有这个学生"},status_code=404)
    book = db.wrong_book(uid)
    if book:
        return {"ok": True, "student": book[0]}
    return {"ok": True, "student": {"uid": uid, "no": "", "name": db.name_of(uid),
                                    "subs": 0, "avg": 0, "wrong": 0,
                                    "points": [], "wrongs": []}}


@app.post("/api/items/{item_id}/mastery")
def mastery(request: Request, item_id: int, payload: dict):
    u = need(request, "student")
    if not u:
        return JSONResponse({"ok": False, "error": "仅学生可自评"}, status_code=403)
    value = payload.get("mastered")
    if not isinstance(value, bool):
        return JSONResponse({"ok": False, "error": "请选择复习状态"}, status_code=400)
    if not db.mark_mastered(u["id"], item_id, value):
        return JSONResponse({"ok": False, "error": "这道题暂不可标记，请刷新错题本"}, status_code=409)
    return {"ok": True, "mastered": value}


@app.get("/api/class")
def my_class(request: Request, task_id: int = 0):
    if not need(request, "teacher"):
        return JSONResponse({"ok": False, "error": "无权限"}, status_code=403)
    report = db.class_report()
    if task_id and db.task_by_id(task_id):
        report["stats"] = build_stats(task_id)
    return {"ok": True, **report}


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
        got = await run_in_threadpool(grader.make_similar, it)
    except grader.GraderError as e:
        return JSONResponse({"ok": False, "error": "暂时无法生成练习，请稍后再试"}, status_code=503)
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
    subs = [s for s in latest.values() if s["status"] == "ok" and s["verify"] != "pending"]
    buckets = {}
    type_all = {}          # 全班错因汇总：{错因: 次数}
    score_list = []
    items = db._items_of([s["id"] for s in subs], compact=True)
    for s in subs:
        score_list.append(s["score"])
        for it in items.get(s["id"], []):
            b = buckets.setdefault(
                it["point"] or "综合",
                {"point": it["point"] or "综合", "total": 0, "wrong": 0, "names": {}, "types": {}},
            )
            b["total"] += 1
            if not it["correct"]:
                b["wrong"] += 1
                b["names"][s["uid"]] = s["name"]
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
            "names": list(b["names"].values()),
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
        "pending": len(latest) - len(subs),
        "pass_rate": round(100 * sum(sc >= 60 for sc in score_list) / len(subs), 1) if subs else None,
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
def render_handout(task, rows, st, named=False):
    """投屏版默认匿名，教师备课版可附上需要跟进的学生。"""
    esc = html.escape
    count = st["count"]
    mode = "教师备课 · 含姓名" if named else "课堂投屏 · 匿名"
    if task.get("paper"):
        mode += " · 模拟测验"
    parts = ["""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>知芽 · 课堂讲评</title><style>
*{box-sizing:border-box}body{font:14px/1.65 "Microsoft YaHei",sans-serif;color:#193d32;max-width:780px;
margin:0 auto;padding:24px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{border-bottom:2px solid #14825b;padding-bottom:12px}
small,footer{color:#526e64;font-size:12px}h1{font-size:23px;margin:4px 0}h2{font-size:16px;margin:0 0 8px}
section,article{break-inside:avoid;margin:16px 0;border:1px solid #cee3da;padding:14px 16px;border-radius:12px}
p,ol{margin:5px 0}ol{padding-left:22px}b{color:#10734d}footer{border-top:1px solid #cee3da;padding-top:10px}
.line{display:grid;grid-template-columns:58px 1fr 45px 52px;align-items:center;gap:8px;font-size:13px;text-align:right;margin:5px 0}
.line span:first-child{text-align:left}.track{background:#edf5ef;border-radius:4px}
i{display:block;border-top:10px solid #199566;border-radius:4px}.low i{border-color:#c67b22}
@media(max-width:480px){body{padding:12px}section,article{padding:12px}.line{gap:4px}h1{font-size:19px}}
@page{size:A4;margin:14mm}@media print{body{padding:0;font-size:12px}section,article{margin:10px 0;padding:10px 12px}
h1{font-size:19px}h2{font-size:14px}i{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
</style></head><body>""",
        f"<header><b>知芽　/　课堂讲评</b>　<small>{mode}</small>",
        f"<h1>{esc(task['title'])}</h1><small>{esc(task['subject'] or '未分类')}　"
        f"已定稿 {count} 人　待确认或复核中 {st['pending']} 人</small></header>",
    ]
    if count:
        parts.append(f"<section><h2>分数分布</h2><p>平均分 <b>{st['avg']}</b>　"
                     f"最高 {st['best']}　最低 {st['worst']}　及格率 <b>{st['pass_rate']}%</b></p>")
        for label, n in st["dist"].items():
            pct = round(100 * n / count, 1)
            style = "line low" if label == "60以下" else "line"
            parts.append(f'<div class="{style}"><span>{esc(label)}</span>'
                         f'<div class="track"><i style="width:{pct}%"></i></div>'
                         f'<span>{n} 人</span><span>{pct:g}%</span></div>')
        parts.append("</section>")
    if rows:
        causes = "　".join(f"{esc(t)} {n} 次" for t, n in st["types"][:4])
        top = rows[0]
        parts.append(f"<section><h2>讲评重点</h2><p>先讲「{esc(top['point'])}」，"
                     f"共 {len(top['names'])} 人在这里出错。请同学先独立订正，再说出易错的一步。</p>"
                     f"<p><b>主要错因</b>　{causes}</p></section>")
    elif count:
        parts.append("<p>已定稿的作业中没有错题。</p>")
    else:
        parts.append("<p>还没有已定稿的作业。请在批改和复核完成后再导出。</p>")
    for i, r in enumerate(rows, 1):
        parts.append(f"<article><h2>{i:02}　{esc(r['point'])}</h2>"
                     f"<p>错误率 <b>{r['rate']}%</b>（{r['wrong']}/{r['total']} 题次）"
                     f"　{len(r['names'])} 人出错　{esc(r['error_type'])}</p>")
        if named:
            parts.append(f"<p><b>跟进学生</b>　{esc('、'.join(r['names']))}</p>")
        parts.append(f"<p><b>教学提示</b>　{esc(r['tip'])}</p>")
        if r["variants"]:
            parts.append("<b>当堂练习</b><ol>")
            parts.extend(f"<li>{esc(v)}</li>" for v in r["variants"])
            parts.append("</ol>")
        parts.append("</article>")
    parts.append("<footer>每人取最近一次有成绩的提交，仅统计已定稿的作业。"
                 "按考点错误率列出前五项，同一人可有多道题。</footer></body></html>")
    return "".join(parts)


@app.get("/api/handout")
def handout(request: Request, task_id: int = 0, force: int = 0, named: bool = False):
    if not need(request, "teacher"):
        return HTMLResponse("<p>无权限</p>", status_code=403)
    task = db.task_by_id(task_id) if task_id else db.active_task()
    if not task:
        return HTMLResponse("<p>还没有作业</p>", status_code=400)

    st = build_stats(task["id"])
    # 只缓存教学内容，不存名单或页面。旧版 HTML 自动失效，分数、姓名总是实时渲染。
    prompts = [{k: r[k] for k in ("point", "rate", "wrong", "total", "error_type")} for r in st["rows"]]
    cached = task.get("handout_html") or ""
    try:
        saved = json.loads(cached) if cached.startswith("{") else {}
    except ValueError:
        saved = {}
    if task.get("paper") and saved.get("examples") and not force:
        saved["material"]=[saved["examples"].get(p["point"],dict(tip="请核对题意。",variants=[])) for p in prompts]
    elif force or saved.get("prompts") != prompts:
        material = grader.make_handout(prompts)
        saved = {"prompts": prompts, "material": material}
        db.set_handout(task["id"], json.dumps(saved, ensure_ascii=False), st["count"])
    rows = [{**m, **r} for r, m in zip(st["rows"], saved["material"])]
    return HTMLResponse(render_handout(task, rows, st, named))


studio.register(app, need, STATIC)
ink.register(app, need, STATIC)
drafts.register(app, need, STATIC)
mentor.register(app, need, STATIC)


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
