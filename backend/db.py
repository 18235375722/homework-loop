"""SQLite 访问层。

只做三件事：建表、取连接、把行数据转成前端友好的 dict。
业务逻辑一律放在 services/ 下，方便换数据库时只改这一层。
"""

import contextlib
import json
import os
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    code          TEXT NOT NULL UNIQUE,      -- 提交码，学生凭它进入任务
    title         TEXT NOT NULL,
    subject       TEXT DEFAULT '',
    deadline      TEXT DEFAULT '',
    question_count INTEGER DEFAULT 8,
    created_by    TEXT DEFAULT 'teacher',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id        INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    student_name   TEXT NOT NULL,
    student_no     TEXT NOT NULL,
    source         TEXT NOT NULL DEFAULT 'student',   -- student / teacher
    image_path     TEXT DEFAULT '',                   -- 相对 data/ 的路径
    text_answer    TEXT DEFAULT '',
    -- 质量前置筛选
    quality_score  INTEGER DEFAULT 0,
    quality_issues TEXT DEFAULT '[]',                 -- [{tag,label,hint}]
    -- 两次批改（原始返回，原样留档，方便事后复盘）
    grade1         TEXT DEFAULT '{}',
    grade2         TEXT DEFAULT '{}',
    conflicts      TEXT DEFAULT '[]',                 -- [题号]
    -- 路由结果
    status         TEXT NOT NULL,                     -- passed / low_confidence / unrecognizable
    reject_reason  TEXT DEFAULT '',
    -- 教师复核
    review_status  TEXT DEFAULT 'pending',            -- pending / reviewed
    final_items    TEXT DEFAULT '[]',                 -- 教师确认后的逐题结论
    released       INTEGER DEFAULT 0,                 -- 是否已放行给学生看
    created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sub_task ON submissions(task_id);
CREATE INDEX IF NOT EXISTS idx_sub_status ON submissions(task_id, status, released);

-- 教师每一次人工修正都落一条，用于校准阈值和提示词
CREATE TABLE IF NOT EXISTS feedbacks (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id        INTEGER NOT NULL,
    submission_id  INTEGER NOT NULL,
    question_no    INTEGER NOT NULL,
    ai1_verdict    TEXT DEFAULT '',
    ai2_verdict    TEXT DEFAULT '',
    teacher_verdict TEXT DEFAULT '',
    created_at     TEXT NOT NULL
);
"""


def ensure_dirs() -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)


def connect() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextlib.contextmanager
def get_conn():
    """with get_conn() as conn: ... 自动 commit / rollback / close。"""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def _loads(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def row_to_submission(row: sqlite3.Row, detail: bool = False) -> dict:
    """把一行 submissions 转成 dict；detail=True 时带上逐题批改明细。"""
    g1 = _loads(row["grade1"], {})
    g2 = _loads(row["grade2"], {})
    data = {
        "id": row["id"],
        "task_id": row["task_id"],
        "student_name": row["student_name"],
        "student_no": row["student_no"],
        "source": row["source"],
        "image_url": "/uploads/" + os.path.basename(row["image_path"]) if row["image_path"] else "",
        "text_answer": row["text_answer"],
        "quality_score": row["quality_score"],
        "quality_issues": _loads(row["quality_issues"], []),
        "conflicts": _loads(row["conflicts"], []),
        "status": row["status"],
        "reject_reason": row["reject_reason"],
        "review_status": row["review_status"],
        "released": bool(row["released"]),
        "created_at": row["created_at"],
        "summary": _summary_of(row, g1, g2),
        # 冲突明细直接随列表返回，教师端不必为每条再发一次详情请求
        "conflict_detail": _conflict_detail(g1, g2, _loads(row["conflicts"], [])),
    }
    if detail:
        data["grade1"] = g1
        data["grade2"] = g2
        data["final_items"] = _loads(row["final_items"], [])
    return data


def _summary_of(row: sqlite3.Row, g1: dict, g2: dict) -> dict:
    items = g1.get("items", [])
    total = len(items)
    right = sum(1 for it in items if it.get("correct"))
    return {
        "question_total": total,
        "first_pass_right": right,
        "first_pass_score": round(right / total * 100) if total else 0,
        "conflict_count": len(_loads(row["conflicts"], [])),
    }


def _conflict_detail(g1: dict, g2: dict, conflicts: list) -> list:
    """把两轮批改在同一道题上的差异摊开，供教师逐题复核。"""
    m1 = {it["qno"]: it for it in g1.get("items", [])}
    m2 = {it["qno"]: it for it in g2.get("items", [])}
    out = []
    for qno in conflicts:
        a, b = m1.get(qno, {}), m2.get(qno, {})
        out.append(
            {
                "qno": qno,
                "ai1_correct": a.get("correct"),
                "ai2_correct": b.get("correct"),
                "ai1_answer": a.get("student_answer", ""),
                "ai2_answer": b.get("student_answer", ""),
                "ai1_conf": a.get("item_conf", 0),
                "ai2_conf": b.get("item_conf", 0),
                "point": a.get("point", ""),
            }
        )
    return out
