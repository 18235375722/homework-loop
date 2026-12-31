"""SQLite 数据层：账号、作业任务、提交、逐题结果。

所有人共用一个数据库文件 server/data/app.db，
老师建账号后，学生在任何设备登录看到的都是同一份数据。
"""
import hashlib
import json
from contextvars import ContextVar
from contextlib import closing
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
DATA.mkdir(exist_ok=True)
UPLOADS = DATA / "uploads"
UPLOADS.mkdir(exist_ok=True)
DB_PATH = DATA / "app.db"

# 置信度低于这个值，这道题退回老师核对。改这里就全局生效（app.py 也从这里取）。
REVIEW_CONF = 0.60

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role TEXT NOT NULL,              -- teacher / student
  username TEXT NOT NULL UNIQUE,   -- 教师账号名 / 学生学号
  name TEXT NOT NULL,
  pwd TEXT NOT NULL,
  created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  uid INTEGER NOT NULL,
  created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  subject TEXT DEFAULT '',
  deadline TEXT DEFAULT '',
  answer_text TEXT DEFAULT '',     -- 老师填的参考答案，可空（空则由模型自行解题）
  answer_image TEXT DEFAULT '',    -- 答案照片文件名，可空
  active INTEGER DEFAULT 1,
  created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id INTEGER NOT NULL,
  uid INTEGER NOT NULL,
  no TEXT NOT NULL,
  name TEXT NOT NULL,
  photo TEXT DEFAULT '',
  quality INTEGER DEFAULT 100,
  issues TEXT DEFAULT '',
  status TEXT DEFAULT 'ok',        -- ok / blur / check / error
  score INTEGER DEFAULT 0,
  note TEXT DEFAULT '',
  summary TEXT DEFAULT '',
  at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sub_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  no TEXT DEFAULT '',
  point TEXT DEFAULT '',
  answer TEXT DEFAULT '',
  correct_answer TEXT DEFAULT '',
  correct INTEGER DEFAULT 0,
  error_type TEXT DEFAULT '',
  conf REAL DEFAULT 1,
  fixed INTEGER DEFAULT 0,
  need_review INTEGER DEFAULT 0,   -- 定稿置信度低于 60%，必须老师看一眼
  disagree INTEGER DEFAULT 0,      -- 两个模型结论不一致：已按高置信度定稿，仅作提示
  changed INTEGER DEFAULT 0,       -- 老师曾改判，不能推算全体准确率
  similar TEXT DEFAULT ''          -- 举一反三：缓存的 3 道变式题（JSON）
);
CREATE TABLE IF NOT EXISTS grade_jobs(
 sid INTEGER PRIMARY KEY, body TEXT, media TEXT, state TEXT, started REAL, created REAL, retries INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS grade_events(
 id INTEGER PRIMARY KEY, sid INTEGER, item_id INTEGER, stage TEXT, verdict INTEGER, conf REAL,
 reason TEXT, actor INTEGER, at TEXT, automatic INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS grade_events_item ON grade_events(item_id);
CREATE INDEX IF NOT EXISTS subs_by_student ON subs(uid,task_id,id);
CREATE INDEX IF NOT EXISTS grade_events_sid ON grade_events(sid,item_id);
CREATE TABLE IF NOT EXISTS audits(
 item_id INTEGER PRIMARY KEY, prediction INTEGER, label INTEGER, auto INTEGER, teacher INTEGER, at TEXT
);
CREATE TABLE IF NOT EXISTS trials(
 task_id INTEGER PRIMARY KEY, manual REAL, assisted REAL, cost REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS sheet_ink(
  sid INTEGER PRIMARY KEY, rev INTEGER NOT NULL, marks TEXT NOT NULL,
  paper TEXT NOT NULL, actor INTEGER NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_drafts(
  actor INTEGER NOT NULL, sid INTEGER NOT NULL, kind TEXT NOT NULL,
  version TEXT NOT NULL, base TEXT NOT NULL, content TEXT, paper TEXT,
  updated REAL NOT NULL, PRIMARY KEY(actor,sid,kind)
);
CREATE INDEX IF NOT EXISTS drafts_submission ON review_drafts(sid);
CREATE TABLE IF NOT EXISTS lessons(
 id INTEGER PRIMARY KEY, task_id INTEGER, point TEXT, title TEXT, guide TEXT, cards TEXT, published TEXT
);
CREATE TABLE IF NOT EXISTS targets(
 lesson INTEGER, uid INTEGER, original INTEGER, total INTEGER, level INTEGER,
 step INTEGER DEFAULT 0, due TEXT, PRIMARY KEY(lesson,uid)
);
CREATE TABLE IF NOT EXISTS practices(
 id INTEGER PRIMARY KEY, lesson INTEGER, uid INTEGER, step INTEGER, level INTEGER,
 response TEXT, correct INTEGER, at TEXT, via TEXT
);
CREATE TABLE IF NOT EXISTS practice_reviews(
 id INTEGER PRIMARY KEY, practice INTEGER, actor INTEGER, previous INTEGER, verdict INTEGER, at TEXT
);
CREATE TABLE IF NOT EXISTS lesson_plans(
 lesson INTEGER PRIMARY KEY, example TEXT NOT NULL, planned TEXT NOT NULL, taught TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS mentor_decks(
 fingerprint TEXT PRIMARY KEY, task_id INTEGER NOT NULL, lesson INTEGER NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS mentor_auto(
 task_id INTEGER PRIMARY KEY, actor INTEGER NOT NULL, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS practice_signals(
 practice INTEGER PRIMARY KEY, confidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS warmups(
 id INTEGER PRIMARY KEY, lesson INTEGER NOT NULL, q TEXT NOT NULL, a TEXT NOT NULL,
 tip TEXT NOT NULL, due TEXT NOT NULL, created TEXT NOT NULL, parent INTEGER UNIQUE
);
CREATE INDEX IF NOT EXISTS warmup_lesson ON warmups(lesson,id);
CREATE TABLE IF NOT EXISTS invitations(
 lesson INTEGER, uid INTEGER, step INTEGER, warmup INTEGER NOT NULL,
 PRIMARY KEY(lesson,uid,step)
);
CREATE INDEX IF NOT EXISTS invitation_warmup ON invitations(warmup);
CREATE INDEX IF NOT EXISTS practice_review_idx ON practice_reviews(practice);
CREATE UNIQUE INDEX IF NOT EXISTS practice_round ON practices(lesson,uid,step);
CREATE INDEX IF NOT EXISTS idx_items_sub ON items(sub_id);
CREATE INDEX IF NOT EXISTS idx_subs_task ON subs(task_id);
"""


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def hash_pwd(pwd: str) -> str:
    salt = secrets.token_hex(16)
    return "pbkdf2$" + salt + "$" + _derive(pwd, salt)


def _derive(pwd, salt):
    return hashlib.pbkdf2_hmac("sha256", pwd.encode(), bytes.fromhex(salt), 600000).hex()


def _matches(pwd, stored):
    if not isinstance(pwd, str):
        return False
    if stored.startswith("pbkdf2$"):
        _, salt, digest = stored.split("$")
        return secrets.compare_digest(digest, _derive(pwd, salt))
    old = hashlib.sha256(("hw-salt:" + pwd).encode()).hexdigest()
    return secrets.compare_digest(old, stored)


scope = ContextVar("teaching_scope", default=(1, ""))


def conn(scoped=True):
    c = sqlite3.connect(DB_PATH, timeout=10)
    room, subject = scope.get()
    c.create_function("room", 0, lambda: room, deterministic=True)
    c.create_function("discipline", 0, lambda: subject, deterministic=True)
    # 仅请求连接创建临时视图，独立备份和迁移工具无需注册自定义函数。
    if scoped:
        c.executescript("""
    CREATE TEMP VIEW v_users AS SELECT * FROM users WHERE class_id=room();
    CREATE TEMP VIEW v_tasks AS SELECT * FROM tasks
      WHERE class_id=room() AND (discipline()='' OR subject=discipline());
    CREATE TEMP VIEW v_subs AS SELECT s.* FROM subs s JOIN v_tasks t ON t.id=s.task_id;
    CREATE TEMP VIEW v_items AS SELECT i.* FROM items i JOIN v_subs s ON s.id=i.sub_id;
    CREATE TEMP VIEW v_lessons AS SELECT l.* FROM lessons l JOIN v_tasks t ON t.id=l.task_id;
        """)
    c.row_factory = sqlite3.Row
    return c


def init():
    c = conn(scoped=False)
    c.executescript(SCHEMA)
    # 初始教师保留管理权限。原有学生、作业和会话默认都属于原班级。
    for table, columns in {
        "items":{"stem":"TEXT NOT NULL DEFAULT ''",
                 "review_day":"TEXT NOT NULL DEFAULT ''", "review_due":"TEXT NOT NULL DEFAULT ''"},
        "users":{"class_id":"INTEGER NOT NULL DEFAULT 1","teaches":"TEXT NOT NULL DEFAULT ''"},
        "sessions":{"selected_class":"INTEGER NOT NULL DEFAULT 1","selected_subject":"TEXT NOT NULL DEFAULT ''"},
        "tasks":{"class_id":"INTEGER NOT NULL DEFAULT 1","paper":"TEXT NOT NULL DEFAULT ''"},
    }.items():
        existing = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for field, spec in columns.items():
            if field not in existing:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {field} {spec}")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS classrooms(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
    INSERT OR IGNORE INTO classrooms VALUES(1,'原班级');
    CREATE TABLE IF NOT EXISTS independent_rooms(
        room INTEGER PRIMARY KEY, owner INTEGER NOT NULL UNIQUE, created INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS signup_time ON independent_rooms(created);
    CREATE INDEX IF NOT EXISTS by_class_task ON tasks(class_id,subject);
    CREATE INDEX IF NOT EXISTS by_class_user ON users(class_id,role);
    """)
    # 老库补字段：讲评提纲缓存
    cols = [r[1] for r in c.execute("PRAGMA table_info(tasks)")]
    if "handout_html" not in cols:
        c.execute("ALTER TABLE tasks ADD COLUMN handout_html TEXT DEFAULT ''")
        c.execute("ALTER TABLE tasks ADD COLUMN handout_n INTEGER DEFAULT -1")
    # 老库补字段：逐题解析
    icols = [r[1] for r in c.execute("PRAGMA table_info(items)")]
    if "analysis" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN analysis TEXT DEFAULT ''")
    if "need_review" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN need_review INTEGER DEFAULT 0")
    if "changed" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN changed INTEGER DEFAULT 0")
    if "disagree" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN disagree INTEGER DEFAULT 0")
    if "similar" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN similar TEXT DEFAULT ''")
    if "mastered" not in icols:
        c.execute("ALTER TABLE items ADD COLUMN mastered INTEGER NOT NULL DEFAULT 0")
    scols = [r[1] for r in c.execute("PRAGMA table_info(subs)")]
    for field in ("reason", "math_check"):
        if field not in icols:
            c.execute(f"ALTER TABLE items ADD COLUMN {field} TEXT DEFAULT ''")
    if "elapsed" not in scols:
        c.execute("ALTER TABLE subs ADD COLUMN elapsed REAL")
    if "summary_edited" not in scols:
        c.execute("ALTER TABLE subs ADD COLUMN summary_edited INTEGER DEFAULT 0")
    if "verify" not in scols:
        # 双模型两段式：初判出分后先给结果，verify='pending' 表示校验模型还在后台复核
        c.execute("ALTER TABLE subs ADD COLUMN verify TEXT DEFAULT ''")
    if not c.execute("SELECT 1 FROM users WHERE role='teacher'").fetchone():
        c.execute(
            "INSERT INTO users(role,username,name,pwd,created) VALUES('teacher','teacher','班主任',?,?)",
            (hash_pwd("123456"), now()),
        )
    # 单进程运行。重启后只恢复尚未产生初判的任务，其余交教师核实。
    c.execute("DELETE FROM grade_jobs WHERE sid NOT IN (SELECT id FROM subs WHERE status='grading')")
    c.execute("UPDATE grade_jobs SET state='waiting' WHERE state='running'")
    c.execute("UPDATE subs SET status='error', note='批改被中断，请重新提交' "
              "WHERE status='grading' AND id NOT IN (SELECT sid FROM grade_jobs)")
    interrupted = [r[0] for r in c.execute("SELECT id FROM subs WHERE verify='pending'")]
    c.commit()
    c.close()
    for sid in interrupted:
        verify_failed(sid, "复核中断，请教师核定")


def get_handout(task_id: int):
    c = conn()
    row = c.execute("SELECT handout_html,handout_n FROM v_tasks WHERE id=?", (task_id,)).fetchone()
    c.close()
    return (row["handout_html"], row["handout_n"]) if row else ("", -1)


def set_handout(task_id: int, html_text: str, n: int):
    c = conn()
    c.execute("UPDATE tasks SET handout_html=?,handout_n=? WHERE id=?", (html_text, n, task_id))
    c.commit()
    c.close()


def create_session(uid: int, *, tab_bound=False) -> str:
    token = ("tab-" if tab_bound else "") + secrets.token_hex(16)
    c = conn()
    c.execute("INSERT INTO sessions(token,uid,created,selected_class) SELECT ?,id,?,class_id FROM users WHERE id=?", (token, now(), uid))
    c.commit()
    c.close()
    return token


def user_by_session(token: str):
    if not token:
        return None
    c = conn(scoped=False)
    row = c.execute(
        """SELECT u.*,s.selected_class,s.selected_subject,a.owner AS private_owner
           FROM sessions s JOIN users u ON u.id=s.uid
           JOIN classrooms b ON b.id=s.selected_class
           LEFT JOIN independent_rooms a ON a.room=u.class_id
           LEFT JOIN independent_rooms selected ON selected.room=s.selected_class
           WHERE s.token=? AND (u.class_id=s.selected_class OR
             (u.role='teacher' AND a.room IS NULL AND selected.room IS NULL))""", (token,)
    ).fetchone()
    c.close()
    return dict(row) if row else None


def name_of(uid):
    c = conn()
    row = c.execute("SELECT name FROM v_users WHERE id=?", (uid,)).fetchone()
    c.close()
    return row["name"] if row else ""


def drop_session(token: str):
    c = conn()
    c.execute("DELETE FROM sessions WHERE token=?", (token,))
    c.commit()
    c.close()


def login(username: str, pwd: str, role: str):
    c = conn()
    row = c.execute(
        "SELECT * FROM users WHERE username=? AND role=?", (username.strip(), role)
    ).fetchone()
    if row and _matches(pwd, row["pwd"]):
        if not row["pwd"].startswith("pbkdf2$"):
            c.execute("UPDATE users SET pwd=? WHERE id=? AND pwd=?", (hash_pwd(pwd), row["id"], row["pwd"]))
            c.commit()
        c.close()
        return dict(row)
    c.close()
    return None


def register_head(username, name, password, classroom):
    """同名班级也独立建班。账号冲突时不保留空班或半成品会话。"""
    digest = hash_pwd(password)
    with closing(conn(False)) as c, c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            return None
        if c.execute("""SELECT count(*) FROM independent_rooms
                      WHERE created > strftime('%s','now')-3600""").fetchone()[0] >= 30:
            raise OverflowError
        room = c.execute("INSERT INTO classrooms(name) VALUES(?)", (classroom,)).lastrowid
        uid = c.execute("""INSERT INTO users(role,username,name,pwd,created,class_id)
                         VALUES('teacher',?,?,?,?,?)""", (username,name,digest,now(),room)).lastrowid
        c.execute("INSERT INTO independent_rooms VALUES(?,?,strftime('%s','now'))", (room,uid))
        return dict(id=uid, role="teacher", name=name)


def teacher_rooms(c, account):
    if account["private_owner"] is not None:
        return c.execute("SELECT * FROM classrooms WHERE id=?", (account["class_id"],)).fetchall()
    return c.execute("""SELECT * FROM classrooms WHERE id NOT IN
                      (SELECT room FROM independent_rooms) ORDER BY id""").fetchall()


def all_tasks():
    """全部作业，新的在前。学生端要能自己挑交哪一份，不再只有最近一份。"""
    c = conn()
    rows = c.execute("SELECT * FROM v_tasks ORDER BY id DESC").fetchall()
    c.close()
    return [dict(r) for r in rows]


def active_task():
    c = conn()
    row = c.execute("SELECT * FROM v_tasks ORDER BY id DESC LIMIT 1").fetchone()
    c.close()
    return dict(row) if row else None


def task_by_id(tid: int):
    c = conn()
    row = c.execute("SELECT * FROM v_tasks WHERE id=?", (tid,)).fetchone()
    c.close()
    return dict(row) if row else None


def task_by_code(code: str):
    c = conn()
    row = c.execute("SELECT * FROM v_tasks WHERE code=?", (code.strip().upper(),)).fetchone()
    c.close()
    return dict(row) if row else None


def new_code() -> str:
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    c = conn()
    while True:
        code = "".join(secrets.choice(chars) for _ in range(6))
        if not c.execute("SELECT 1 FROM tasks WHERE code=?", (code,)).fetchone():
            c.close()
            return code


def add_task(title, subject, deadline, answer_text, answer_image) -> int:
    code = new_code()
    subject = scope.get()[1] or subject
    c = conn()
    cur = c.execute(
        "INSERT INTO tasks(code,title,subject,deadline,answer_text,answer_image,created,class_id)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (code, title, subject, deadline, answer_text, answer_image, now(), scope.get()[0]),
    )
    c.commit()
    tid = cur.lastrowid
    c.close()
    return tid


def add_user(role, username, name, pwd, teaches="") -> tuple[bool, str]:
    c = conn()
    exists = c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone()
    if exists:
        c.close()
        return False, "账号已存在"
    c.execute(
        "INSERT INTO users(role,username,name,pwd,created,class_id,teaches) VALUES(?,?,?,?,?,?,?)",
        (role, username, name, hash_pwd(pwd), now(), scope.get()[0], teaches),
    )
    c.commit()
    c.close()
    return True, ""


def change_pwd(uid, old, new, keep_token="") -> bool:
    """本人改密码：先核对原密码。"""
    c = conn()
    row = c.execute("SELECT pwd FROM users WHERE id=?", (uid,)).fetchone()
    if not row or not _matches(old, row["pwd"]):
        c.close()
        return False
    if not c.execute("UPDATE users SET pwd=? WHERE id=? AND pwd=?", (hash_pwd(new), uid, row["pwd"])).rowcount:
        c.close()
        return False
    c.execute("DELETE FROM sessions WHERE uid=? AND token!=?", (uid, keep_token))
    c.commit()
    c.close()
    return True


def reset_pwd(username, pwd) -> bool:
    c = conn()
    cur = c.execute("UPDATE users SET pwd=? WHERE username=? AND role='student' AND class_id=room()", (hash_pwd(pwd), username))
    if cur.rowcount:
        c.execute("DELETE FROM sessions WHERE uid=(SELECT id FROM v_users WHERE username=?)", (username,))
    c.commit()
    ok = cur.rowcount > 0
    c.close()
    return ok


def add_sub(task_id, uid, no, name, photo, quality, issues) -> int:
    c = conn()
    cur = c.execute(
        "INSERT INTO subs(task_id,uid,no,name,photo,quality,issues,at) VALUES(?,?,?,?,?,?,?,?)",
        (task_id, uid, no, name, photo, quality, issues, now()),
    )
    c.commit()
    sid = cur.lastrowid
    c.close()
    return sid


def set_sub_result(sid, status, score, note, summary):
    c = conn()
    c.execute(
        "UPDATE subs SET status=?,score=?,note=?,summary=? WHERE id=?",
        (status, score, note, summary, sid),
    )
    c.commit()
    c.close()


def set_verify(sid, state: str):
    """标记这份作业是否还在等后台复核（'pending' / ''）。"""
    c = conn()
    c.execute("UPDATE subs SET verify=? WHERE id=?", (state or "", sid))
    c.commit()
    c.close()


def apply_verify(sid, items, status, score, note):
    """把后台复核后的逐题结论写回数据库（老师已经改判过的题不动）。"""
    c = conn()
    c.execute("BEGIN IMMEDIATE")
    rows = c.execute("SELECT id, no, fixed FROM items WHERE sub_id=? ORDER BY seq", (sid,)).fetchall()
    by_no = {str(r["no"]): (r["id"], r["fixed"]) for r in rows}
    for it in items:
        hit = by_no.get(str(it.get("no")))
        if not hit:
            continue
        iid, fixed = hit
        _event(c, sid, iid, "复核", bool(it.get("correct")), it.get("confidence"),
               it.get("reason", "") or ("两次判读不一致" if it.get("disagree") else ""),
               automatic=not fixed and not it.get("need_review") and it.get("confidence",0)>=REVIEW_CONF)
        if fixed:
            continue
        c.execute(
            "UPDATE items SET correct=?, correct_answer=?, error_type=?, analysis=?,"
            " conf=?, disagree=?, need_review=?, reason=?, math_check=? WHERE id=?",
            (1 if it.get("correct") else 0, it.get("correct_answer", ""), it.get("error_type", ""),
             it.get("analysis", ""), float(it.get("confidence", 1) or 0),
             1 if it.get("disagree") else 0, 1 if it.get("need_review") else 0,
             it.get("reason", ""), it.get("math_check", ""), iid),
        )
    # 复核期间可能有人改判或删题，不能用旧卷算出的分数覆盖老师的结果。
    if any(r["fixed"] for r in rows) or len(rows) != len(items):
        _recalculate(c, sid)
        c.execute("UPDATE subs SET verify='' WHERE id=?", (sid,))
    else:
        c.execute("UPDATE subs SET status=?, score=?, note=?, verify='' WHERE id=?",
                  (status, score, note, sid))
    c.commit()
    c.close()


def set_summary(sid, text: str) -> bool:
    """老师手改评语。AI 生成的那份被覆盖，标记 summary_edited=1 留个痕。"""
    c = conn()
    cur = c.execute(
        "UPDATE subs SET summary=?, summary_edited=1 WHERE id=? AND id IN (SELECT id FROM v_subs)",
        (str(text or "").strip()[:1000], sid),
    )
    ok = cur.rowcount > 0
    c.commit()
    c.close()
    return ok


def _event(c, sid, iid, stage, correct, conf, reason, actor=None, automatic=False):
    c.execute("INSERT INTO grade_events(sid,item_id,stage,verdict,conf,reason,actor,at,automatic)"
              " VALUES(?,?,?,?,?,?,?,?,?)", (sid, iid, stage, int(correct), conf, reason, actor, now(), int(automatic)))


def verify_failed(sid, reason="复核未完成，请教师核定"):
    with closing(conn()) as c, c:
        c.execute("UPDATE items SET need_review=1, reason=? WHERE sub_id=? AND fixed=0", (reason, sid))
        for r in c.execute("SELECT * FROM items WHERE sub_id=? AND fixed=0", (sid,)):
            _event(c, sid, r["id"], "复核异常", r["correct"], r["conf"], reason)
        _recalculate(c, sid)
        c.execute("UPDATE subs SET verify='failed' WHERE id=?", (sid,))


def bounds(items):
    pending = [r for r in items if not r["fixed"] and (r["need_review"] or r["conf"] < REVIEW_CONF)]
    known = sum(bool(r["correct"]) for r in items) - sum(bool(r["correct"]) for r in pending)
    n = max(len(items), 1)
    return dict(low=round(known*100/n), high=round((known+len(pending))*100/n), pending=len(pending))


def add_ranges(rows):
    ids = [s["id"] for s in rows if s["status"] == "check"]
    items = _items_of(ids)
    for s in rows:
        s["bounds"] = bounds(items[s["id"]]) if s["id"] in items else None
    return rows


def _record_items(c, sid, items, stage):
    for i, it in enumerate(items, 1):
        cur = c.execute(
            "INSERT INTO items(sub_id,seq,no,point,answer,correct_answer,correct,error_type,conf,analysis,"
            "need_review,disagree,reason,math_check,stem) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, i, str(it.get("no", i)), it.get("point", ""), it.get("answer", ""),
             it.get("correct_answer", ""), int(bool(it.get("correct"))), it.get("error_type", ""),
             float(it.get("confidence", 1) or 0), it.get("analysis", ""), int(bool(it.get("need_review"))),
             int(bool(it.get("disagree"))), it.get("reason", ""), it.get("math_check", ""), it.get("stem","")),
        )
        _event(c, sid, cur.lastrowid, stage, bool(it.get("correct")), it.get("confidence"),
               it.get("reason", ""), automatic=stage=="单次判读" and not it.get("need_review") and it.get("confidence",0)>=REVIEW_CONF)


def add_items(sid, items):
    with closing(conn()) as c, c:
        _record_items(c, sid, items, "初判")


def save_initial(sid, items, status, score, note, summary, verify, elapsed):
    with closing(conn()) as c, c:
        cur = c.execute("UPDATE subs SET status=?, score=?, note=?, summary=?, verify=?, elapsed=? WHERE id=?",
                        (status, score, note, summary, "pending" if verify else "single", elapsed, sid))
        if cur.rowcount:
            _record_items(c, sid, items, "初判" if verify else "单次判读")


def del_sub(sid):
    """老师删掉一份提交：逐题结果一起删，讲评缓存作废。
    剩下几次的「第几版」是按现存记录重新数的，删完自动变成 1、2、3。"""
    c = conn()
    row = c.execute("SELECT task_id FROM v_subs WHERE id=?", (sid,)).fetchone()
    if not row:
        c.close()
        return False
    tid = row["task_id"]
    c.execute("DELETE FROM grade_jobs WHERE sid=?", (sid,))
    c.execute("DELETE FROM audits WHERE item_id IN (SELECT id FROM v_items WHERE sub_id=?)", (sid,))
    c.execute("DELETE FROM grade_events WHERE sid=?", (sid,))
    c.execute("DELETE FROM sheet_ink WHERE sid=?", (sid,))
    c.execute("DELETE FROM review_drafts WHERE sid=?", (sid,))
    c.execute("DELETE FROM items WHERE sub_id=?", (sid,))
    c.execute("DELETE FROM subs WHERE id=?", (sid,))
    c.execute("UPDATE tasks SET handout_html='', handout_n=-1 WHERE id=?", (tid,))
    c.commit()
    c.close()
    return True


def sub_detail(sid):
    c = conn()
    s = c.execute("SELECT s.*, EXISTS(SELECT 1 FROM sheet_ink WHERE sid=s.id AND marks!='[]') AS has_ink "
                  "FROM v_subs s WHERE s.id=?", (sid,)).fetchone()
    if not s:
        c.close()
        return None
    items = c.execute("SELECT * FROM v_items WHERE sub_id=? ORDER BY seq", (sid,)).fetchall()
    c.close()
    d = dict(s)
    d["items"] = [dict(i) for i in items]
    d["bounds"] = bounds(items)
    return d


def fix_item(item_id, correct: bool, actor=None):
    """记录教师是否曾改判，与独立抽检分开统计。"""
    c = conn()
    c.execute("BEGIN IMMEDIATE")
    row = c.execute("SELECT sub_id, correct FROM v_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        c.close()
        return None
    new = 1 if correct else 0
    moved = 1 if int(row["correct"]) != new else 0
    c.execute(
        "UPDATE items SET correct=?, fixed=1, need_review=0, mastered=CASE WHEN correct=? THEN mastered ELSE 0 END,"
        " review_day=CASE WHEN correct=? THEN review_day ELSE '' END,"
        " review_due=CASE WHEN correct=? THEN review_due ELSE '' END,"
        " changed=CASE WHEN changed=1 THEN 1 ELSE ? END WHERE id=?",
        (new, new, new, new, moved, item_id),
    )
    _event(c, row["sub_id"], item_id, "教师核定", new, None, "改判" if moved else "确认", actor)
    _recalculate(c, row["sub_id"])
    c.commit()
    sid = row["sub_id"]
    c.close()
    return sid


def del_item(item_id):
    """老师删掉一道题（多半是照片边缘残缺、模型自己补出来的）。返回所属提交 id。"""
    c = conn()
    row = c.execute("SELECT sub_id FROM v_items WHERE id=?", (item_id,)).fetchone()
    if not row:
        c.close()
        return None
    c.execute("DELETE FROM items WHERE id=?", (item_id,))
    _recalculate(c, row["sub_id"])
    c.commit()
    sid = row["sub_id"]
    c.close()
    return sid


def _recalculate(c, sid):
    """按逐题结果重算分数；置信度低于 60% 的题决定是否仍在待核对。"""
    items = c.execute("SELECT correct,conf,fixed,need_review FROM items WHERE sub_id=?", (sid,)).fetchall()
    if not items:
        c.execute("UPDATE subs SET status='error', score=0, note='没有可计分题目，请重新提交' WHERE id=?", (sid,))
        return
    score = bounds(items)["low"]
    pending = [i for i in items if (i["conf"] < REVIEW_CONF or i["need_review"]) and not i["fixed"]]
    status = "check" if pending else "ok"
    note = f"有 {len(pending)} 题待老师确认" if pending else ""
    c.execute("UPDATE subs SET status=?, score=?, note=? WHERE id=?", (status, score, note, sid))


def ai_stats():
    """教师核定工作量：AI 初判了多少题、老师改了几题、还有几题待确认。"""
    c = conn()
    total = c.execute("SELECT COUNT(*) FROM v_items").fetchone()[0]
    fixed = c.execute("SELECT COUNT(*) FROM v_items WHERE fixed=1").fetchone()[0]
    changed = c.execute("SELECT COUNT(*) FROM v_items WHERE changed=1").fetchone()[0]
    pending = c.execute("SELECT COUNT(*) FROM v_items WHERE need_review=1 AND fixed=0").fetchone()[0]
    subs = c.execute("SELECT COUNT(*) FROM v_subs").fetchone()[0]
    ok = c.execute("SELECT COUNT(*) FROM v_subs WHERE status IN ('ok','check')").fetchone()[0]
    c.close()
    return {
        "items": total,
        "reviewed": fixed,
        "changed": changed,
        "pending": pending,
        "subs": subs,
        "graded": ok,
        # 老师看过的题里，AI 判断被推翻的比例
        "change_rate": round(changed / fixed * 100, 1) if fixed else 0.0,
    }


def _with_attempt(rows):
    """给同一份作业的多次提交编号：第1次、第2次……（按提交先后）。"""
    seen = {}
    out = []
    for r in sorted(rows, key=lambda x: x["id"]):
        n = seen.get((r["task_id"], r["uid"]), 0) + 1
        seen[(r["task_id"], r["uid"])] = n
        d = dict(r)
        d["attempt"] = n
        out.append(d)
    return out


def list_subs(task_id):
    c = conn()
    rows = c.execute(
        "SELECT * FROM v_subs WHERE task_id=? ORDER BY no", (task_id,)
    ).fetchall()
    c.close()
    return add_ranges(sorted(_with_attempt(rows), key=lambda r: (r["no"], r["attempt"])))


def my_subs(task_id, uid):
    c = conn()
    rows = c.execute(
        "SELECT s.*, EXISTS(SELECT 1 FROM sheet_ink WHERE sid=s.id AND marks!='[]') AS has_ink "
        "FROM v_subs s WHERE task_id=? AND uid=? ORDER BY id", (task_id, uid)
    ).fetchall()
    c.close()
    return add_ranges(list(reversed(_with_attempt(rows))))      # 最新的排最前


def students():
    c = conn()
    rows = c.execute("SELECT * FROM v_users WHERE role='student' ORDER BY username").fetchall()
    c.close()
    return [dict(r) for r in rows]


def student_overview(task_id=0):
    """老师端「全部学生」名单：每人累计提交/平均分 + 本次作业最新一份的状态。"""
    c = conn()
    stus = [dict(r) for r in c.execute(
        "SELECT id AS uid, username AS no, name FROM v_users WHERE role='student'").fetchall()]
    # 整班共用一次聚合查询和一次按任务查询，避免逐人重复查询。
    counts = {r["uid"]:r for r in c.execute(
        "SELECT uid, count(*) AS n, AVG(CASE WHEN status='ok' AND verify!='pending' THEN score END) AS avg "
        "FROM v_subs GROUP BY uid")}
    current = {r["uid"]:r for r in c.execute(
        "SELECT id,uid,status,verify,score,at FROM v_subs WHERE task_id=? ORDER BY id", (task_id,))} if task_id else {}
    out = []
    for st in stus:
        total = counts.get(st["uid"])
        cur = current.get(st["uid"])
        out.append({
            "uid": st["uid"], "no": st["no"], "name": st["name"],
            "subs": total["n"] if total else 0,
            "avg": round(total["avg"] or 0, 1) if total else 0,
            "cur_status": (cur["status"] if cur else "none"),
            "cur_verify": (cur["verify"] if cur else ""),
            "cur_score": (cur["score"] if cur else 0),
            "cur_sub": (cur["id"] if cur else 0),
            "cur_at": (cur["at"] if cur else ""),
        })
    c.close()
    out.sort(key=lambda r: (0, int(r["no"])) if str(r["no"]).isdigit() else (1, str(r["no"])))
    return out


def student_by_uid(uid):
    c = conn()
    r = c.execute("SELECT id AS uid, username AS no, name FROM v_users WHERE id=? AND role='student'", (uid,)).fetchone()
    c.close()
    return dict(r) if r else None


def student_subs(uid):
    """某个学生的全部作业记录（跨作业），最新的在前。"""
    c = conn()
    rows = c.execute(
        "SELECT s.*, COALESCE(t.title,'') AS task_title, COALESCE(t.subject,'') AS subject "
        "FROM v_subs s LEFT JOIN v_tasks t ON t.id=s.task_id WHERE s.uid=? ORDER BY s.id", (uid,)).fetchall()
    c.close()
    return add_ranges(sorted(_with_attempt(rows), key=lambda r: -r["id"]))


def set_note(sid, note):
    c = conn()
    c.execute("UPDATE subs SET note=? WHERE id=? AND id IN (SELECT id FROM v_subs)", (note, sid))
    c.commit()
    c.close()


# ---------------- 错题本 ----------------
def item_by_id(item_id):
    c = conn()
    row = c.execute("SELECT * FROM v_items WHERE id=?", (item_id,)).fetchone()
    c.close()
    return dict(row) if row else None


# 错题本、复习、变式题和教师名单共用同一条核定规则。s 为班级范围内的提交，i 为单题。
_CONFIRMED = """s.status IN ('ok','check') AND COALESCE(s.verify,'')!='pending'
                 AND (i.fixed=1 OR (i.need_review=0 AND i.conf>=:threshold))"""


def item_status(item_id):
    with closing(conn()) as c:
        return c.execute(f"""SELECT s.uid,({_CONFIRMED}) AS confirmed
                             FROM items i JOIN v_subs s ON s.id=i.sub_id WHERE i.id=:item""",
                         dict(threshold=REVIEW_CONF, item=item_id)).fetchone()


def review_reference(item):
    if item["fixed"] and item["correct"]:
        return item["answer"] or item["correct_answer"] or ""
    if item["changed"] and item["answer"] == item["correct_answer"]:
        return ""
    return item["correct_answer"] or ""


def set_item_similar(item_id, text):
    c = conn()
    c.execute("UPDATE items SET similar=? WHERE id=?", (text, item_id))
    c.commit()
    c.close()


def _latest_ok_subs(where="", args=()):
    """每个学生每份作业只取最新那次成功提交，避免重复提交影响班级统计。"""
    c = conn()
    rows = c.execute(
        "SELECT s.*, t.title AS task_title, t.subject AS subject "
        "FROM v_subs s JOIN v_tasks t ON t.id=s.task_id "
        "WHERE s.status='ok' AND s.verify!='pending' "
        "  AND s.id=(SELECT MAX(s2.id) FROM v_subs s2 WHERE s2.uid=s.uid AND s2.task_id=s.task_id "
        "            AND s2.status IN ('ok','check')) " + where +
        " ORDER BY s.no",
        args,
    ).fetchall()
    c.close()
    return [dict(r) for r in rows]


def _items_of(sub_ids, *, compact=False):
    if not sub_ids:
        return {}
    marks = ",".join("?" * len(sub_ids))
    c = conn()
    fields = "sub_id,correct,point,error_type,no" if compact else "*"
    rows = c.execute(
        f"SELECT {fields} FROM v_items WHERE sub_id IN ({marks}) ORDER BY sub_id, seq", tuple(sub_ids)
    ).fetchall()
    c.close()
    out = {}
    for r in rows:
        out.setdefault(r["sub_id"], []).append(dict(r))
    return out


# 错题按题收录，教师看板的成绩统计仍然使用 _latest_ok_subs。
def review_material(c, uid):
    """错题本逐次保留错答。仅每日练习合并重复题，避免同一天反复练同一道。"""
    rows = c.execute(f"""
        SELECT s.task_id,s.id AS sub_id,s.at,s.photo,s.status,s.verify,t.title AS task,t.subject,t.paper,
               i.id,i.seq,i.no,i.stem,i.point,i.answer,i.correct_answer,i.correct,i.error_type,i.analysis,
               i.conf,i.fixed,i.changed,i.mastered,i.review_day,i.review_due,({_CONFIRMED}) AS confirmed
        FROM v_subs s JOIN v_tasks t ON t.id=s.task_id
        LEFT JOIN items i ON i.sub_id=s.id
        WHERE s.uid=:uid ORDER BY s.id DESC,i.seq
    """, dict(uid=uid, threshold=REVIEW_CONF))
    info = dict(waiting=0, grading=0, retry=0)
    submissions, questions, papers = {}, {}, {}
    confirmed, stems = [], {}
    for r in rows:
        tid, sid = r["task_id"], r["sub_id"]
        if sid not in submissions:
            submissions[sid] = tid
            if r["status"] == "grading" or r["verify"] == "pending":
                info["grading"] += 1
            elif r["status"] in ("error", "blur"):
                info["retry"] += 1
        if not r["confirmed"]:
            if r["id"] and r["status"] in ("ok", "check") and r["verify"] != "pending":
                info["waiting"] += 1
            continue
        no = (r["no"] or "").strip() or str(r["seq"])
        stem = (r["stem"] or "").strip()
        if r["paper"] and no.isdecimal() and len(no) < 4:
            if tid not in papers:
                try:
                    papers[tid] = json.loads(r["paper"])
                except ValueError:
                    papers[tid] = []
            paper = papers[tid]
            if isinstance(paper, list) and 0 < int(no) <= len(paper) and isinstance(paper[int(no)-1], str):
                stem = paper[int(no)-1] or stem
        # 有的正答没有抄录题干。仅在同作业、同题号和同参考答案唯一对应时关联题干。
        match = (tid, no, (r["correct_answer"] or "").strip())
        if stem:
            stems.setdefault(match, set()).add(" ".join(stem.split()))
        confirmed.append((r, match, stem))
    attempts, totals = {}, {}
    for sid, tid in reversed(submissions.items()):
        totals[tid] = totals.get(tid, 0) + 1
        attempts[sid] = totals[tid]
    wrongs = []
    for r, match, stem in confirmed:
        tid, no, answer = match
        names = stems.get(match, ())
        if not stem and len(names) == 1:
            stem = next(iter(names))
        key = (tid, no, " ".join(stem.split()) or answer)
        newer = questions.get(key)
        if newer and r["correct"]:
            continue
        item = {k:r[k] for k in ("id","sub_id","seq","at","task","subject","photo","answer",
                                   "analysis","conf","review_day","review_due")}
        if r["changed"]:
            item["analysis"] = ""
        reason = r["error_type"] or ("未分类" if (r["answer"] or "").strip() else "未作答")
        corrected = bool(newer and (not newer["mistakes"] or newer["corrected"]))
        item.update(no=no, stem=stem, point=r["point"] or "综合", need_review=False,
                    task_id=tid, attempt=attempts[r["sub_id"]], attempts=totals[tid],
                    correct_answer=review_reference(r), mastered=bool(r["mastered"]),
                    error_type="老师改判" if r["changed"] else reason,
                    mistakes=int(not r["correct"]), corrected=corrected)
        if not r["correct"]:
            wrongs.append(item)
        if newer and newer["mistakes"]:
            newer["mistakes"] += 1
        else:
            questions[key] = item.copy()
    info.update(confirmed=len(confirmed), submissions=len(submissions), assignments=len(totals))
    return wrongs, list(questions.values()), info


def mark_mastered(uid, item_id, mastered):
    """自评仅针对本人的已确认错题，同卷其他题待核定不影响此题。"""
    with closing(conn()) as c, c:
        cur = c.execute(f"""
            UPDATE items SET mastered=:value WHERE id IN (
                SELECT i.id FROM items i JOIN v_subs s ON s.id=i.sub_id
                WHERE i.id=:item AND i.correct=0 AND s.uid=:uid AND {_CONFIRMED})
        """, dict(value=int(mastered), item=item_id, uid=uid, threshold=REVIEW_CONF))
        return cur.rowcount == 1


def student_book(uid):
    with closing(conn()) as c:
        user = c.execute("SELECT username,name FROM v_users WHERE role='student' AND id=?", (uid,)).fetchone()
        if not user:
            return None
        wrongs, _, info = review_material(c, uid)
    for q in wrongs:
        q.pop("mistakes")
        q.pop("review_day")
        q.pop("review_due")
    scores = [s["score"] for s in _latest_ok_subs("AND s.uid=?", (uid,))]
    return dict(uid=uid, no=user["username"], name=user["name"], subs=len(scores),
                avg=round(sum(scores)/len(scores), 1) if scores else 0,
                wrongs=wrongs, wrong=len(wrongs), points=_top_points(wrongs, 3), **info)


def wrong_book(uid=None):
    """兼容已有单人和全班查询，单人无定稿、无错题时返回空列表。"""
    if uid is not None:
        book = student_book(uid)
        return [book] if book and (book["subs"] or book["wrong"]) else []
    return [student_book(u["id"]) for u in students()]


def _top_points(wrongs, n=3):
    cnt = {}
    for w in wrongs:
        cnt[w["point"]] = cnt.get(w["point"], 0) + 1
    return [k for k, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def class_report():
    """老师「我的班级」：每人概况 + 全班薄弱点排行。"""
    subs = _latest_ok_subs()
    items = _items_of([s["id"] for s in subs], compact=True)
    with closing(conn()) as c:
        people = {r["id"]:dict(uid=r["id"], no=r["username"], name=r["name"], scores=[], errors=[])
                  for r in c.execute("SELECT id,username,name FROM v_users WHERE role='student'")}

        # 名单上的错题本计数涵盖历次作业，班级平均分和错题率仍只看最新定稿。
        for row in c.execute(f"""
            SELECT s.uid,COUNT(DISTINCT s.id) AS attempts,
                   SUM(CASE WHEN i.correct=0 AND {_CONFIRMED} THEN 1 ELSE 0 END) AS n
            FROM v_subs s LEFT JOIN items i ON i.sub_id=s.id GROUP BY s.uid
        """, dict(threshold=REVIEW_CONF)):
            if row["uid"] in people:
                people[row["uid"]].update(attempts=row["attempts"], book_count=row["n"])

    total_items = wrong_items = 0
    by_point, by_type = {}, {}
    for s in subs:
        person = people.setdefault(s["uid"],dict(uid=s["uid"],no=s["no"],name=s["name"],scores=[],errors=[]))
        person["scores"].append(s["score"])
        for it in items.get(s["id"], []):
            total_items += 1
            pt = it["point"] or "综合"
            b = by_point.setdefault(pt, {"point": pt, "total": 0, "wrong": 0, "names": {}, "types": {}})
            b["total"] += 1
            if it["correct"]:
                continue
            person['errors'].append({'point':pt})
            wrong_items += 1
            b["wrong"] += 1
            b["names"][s["uid"]] = s["name"]
            t = it["error_type"] or "未作答"
            b["types"][t] = b["types"].get(t, 0) + 1
            by_type[t] = by_type.get(t, 0) + 1

    weak = []
    for b in by_point.values():
        if not b["wrong"]:
            continue
        main = max(b["types"].items(), key=lambda kv: kv[1])[0]
        weak.append({
            "point": b["point"], "total": b["total"], "wrong": b["wrong"],
            "rate": round(b["wrong"] / b["total"] * 100, 1),
            "names": sorted(b["names"].values()), "error_type": main,
        })
    weak.sort(key=lambda r: (-r["rate"], -r["wrong"]))

    scores = [s["score"] for s in subs]
    for p in people.values():
        grades, errors = p.pop("scores"), p.pop("errors")
        p.update(subs=len(grades),avg=round(sum(grades)/len(grades),1) if grades else 0,
                 wrong=len(errors),points=_top_points(errors))
    roster = sorted(people.values(),key=lambda r:(0,int(r["no"])) if str(r["no"]).isdigit() else (1,str(r["no"])))
    return {
        "students": roster,
        "weak": weak,
        "error_types": [{"type": k, "n": v} for k, v in
                        sorted(by_type.items(), key=lambda kv: -kv[1])],
        "total_subs": len(subs),
        "total_items": total_items,
        "wrong_items": wrong_items,
        "wrong_rate": round(wrong_items / total_items * 100, 1) if total_items else 0.0,
        "avg": round(sum(scores) / len(scores), 1) if scores else 0,
    }
