"""提交流水线：一次提交流经「质量筛选 → 两次批改 → 可信度判定 → 入库」。

学生端提交、教师代传、演示数据初始化，都复用这里的 ingest()，
保证三条入口的判定规则完全一致。
"""

import json
import os
import uuid
from datetime import datetime

from .. import config
from ..db import get_conn
from . import grading, quality


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _save_image(file_bytes: bytes, filename: str) -> str:
    """落盘到 data/uploads，返回相对 data/ 的路径。"""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        ext = ".jpg"
    name = f"{uuid.uuid4().hex[:12]}{ext}"
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(config.UPLOAD_DIR, name), "wb") as f:
        f.write(file_bytes)
    return os.path.join("uploads", name)


def ingest(
    task_id: int,
    student_name: str,
    student_no: str,
    source: str = "student",
    image_bytes: bytes | None = None,
    filename: str = "",
    text_answer: str = "",
    force_conflict: list[int] | None = None,
) -> dict:
    """核心流水线。返回一份完整的提交记录（含判定结果），供前端直接渲染。

    force_conflict：仅用于演示 / 测试，强制指定题号在两轮批改中结论相反，
    用来稳定复现「低可信度退回」分支，正常提交不要传。
    """
    # ---------- 1. 照片质量前置筛选 ----------
    if image_bytes:
        q = quality.check_photo(image_bytes, filename)
        image_path = _save_image(image_bytes, filename)
    else:
        # 纯文字作答没有拍照环节，直接视为高质量；真实项目里可加"文本长度/空白检测"
        q = {"score": 100, "passed": True, "issues": [], "provider": "text", "threshold": config.QUALITY_THRESHOLD}
        image_path = ""

    # ---------- 2. 两次批改（质量不过关的作业不进批改队列，省成本） ----------
    if q["passed"]:
        # 用「任务 + 学号」做批改随机种子，保证同一份作业每次运行结果稳定，便于复现问题
        stub = {"student_no": student_no, "text_answer": text_answer, "id": f"{task_id}-{student_no}"}
        g1, g2 = grading.grade_twice(stub)
        # 演示用：强制制造两轮分歧，稳定复现「低可信度退回」
        if force_conflict:
            second = {it["qno"]: it for it in g2.get("items", [])}
            for qno in force_conflict:
                it = second.get(qno)
                if it:
                    it["correct"] = not it["correct"]
                    it["item_conf"] = min(float(it.get("item_conf", 0.7)), 0.66)
                    it["error_type"] = "" if it["correct"] else (it.get("error_type") or "概念混淆")
        cmp = grading.compare_grades(g1, g2)
    else:
        g1, g2 = {}, {}
        cmp = {"conflicts": [], "pairs": [], "agree_rate": 0.0, "min_conf": 0.0}

    status, reason = grading.decide_status(q, cmp)

    # 教师代传的低质量照片：直接进「不可识别退回」，并标清楚是代传来源
    if status == "unrecognizable" and source == "teacher":
        reason = "教师代传 · " + reason

    # ---------- 3. 入库 ----------
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO submissions
               (task_id, student_name, student_no, source, image_path, text_answer,
                quality_score, quality_issues, grade1, grade2, conflicts,
                status, reject_reason, review_status, final_items, released, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                task_id, student_name, student_no, source, image_path, text_answer,
                q["score"], json.dumps(q["issues"], ensure_ascii=False),
                json.dumps(g1, ensure_ascii=False), json.dumps(g2, ensure_ascii=False),
                json.dumps(cmp["conflicts"]),
                status, reason, "pending", "[]", 0, _now(),
            ),
        )
        sub_id = cur.lastrowid

    return {
        "id": sub_id,
        "student_name": student_name,
        "student_no": student_no,
        "source": source,
        "status": status,
        "reject_reason": reason,
        "quality": q,
        "conflicts": cmp["conflicts"],
        "agree_rate": cmp["agree_rate"],
        "image_path": image_path,
    }


def review_submission(submission_id: int, corrections: list[dict], action: str = "confirm") -> dict:
    """教师复核一条低可信度作业。

    corrections: [{"qno": 3, "teacher_correct": true}]
    action     : confirm（复核完成，等待统一释放） / notify（通知重拍） / offline（转线下）
    每次修正都会写一条 feedback，用于后续校准阈值与提示词。
    """
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        if not row:
            raise ValueError("提交记录不存在")

        g1 = json.loads(row["grade1"] or "{}")
        g2 = json.loads(row["grade2"] or "{}")
        m2 = {it["qno"]: it for it in g2.get("items", [])}

        # 以第一轮结果为底稿，用教师判定覆盖
        final_items = [dict(it) for it in g1.get("items", [])]
        by_qno = {it["qno"]: it for it in final_items}
        corrections = corrections or []

        for c in corrections:
            qno = int(c.get("qno"))
            target = by_qno.get(qno)
            if not target:
                continue
            teacher_ok = bool(c.get("teacher_correct"))
            ai1 = bool(target.get("correct"))
            ai2 = bool(m2.get(qno, {}).get("correct")) if qno in m2 else ai1

            if teacher_ok == ai1 and teacher_ok == ai2:
                continue  # 教师与两轮 AI 都一致，不算修正

            target["correct"] = teacher_ok
            target["teacher_override"] = True
            target["error_type"] = "" if teacher_ok else (target.get("error_type") or "概念混淆")

            conn.execute(
                """INSERT INTO feedbacks
                   (task_id, submission_id, question_no, ai1_verdict, ai2_verdict, teacher_verdict, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    row["task_id"], submission_id, qno,
                    "对" if ai1 else "错", "对" if ai2 else "错",
                    "对" if teacher_ok else "错", _now(),
                ),
            )

        if action == "confirm":
            new_status, review_status = row["status"], "reviewed"
        elif action == "notify":
            new_status, review_status = "unrecognizable", "reviewed"
            conn.execute(
                "UPDATE submissions SET reject_reason = ? WHERE id = ?",
                ("教师复核：照片无法识别，已通知学生重拍", submission_id),
            )
        elif action == "offline":
            new_status, review_status = "unrecognizable", "reviewed"
            conn.execute(
                "UPDATE submissions SET reject_reason = ? WHERE id = ?",
                ("教师复核：转线下批改，不计入班级统计", submission_id),
            )
        else:
            raise ValueError("未知的复核动作")

        conn.execute(
            "UPDATE submissions SET final_items = ?, review_status = ?, status = ? WHERE id = ?",
            (json.dumps(final_items, ensure_ascii=False), review_status, new_status, submission_id),
        )

    return {"id": submission_id, "status": new_status, "review_status": review_status}


def release_task(task_id: int) -> dict:
    """释放结果：把「直接通过」和「已复核」的作业一次性放行给学生看。

    释放时把 passed 的 final_items 补齐（成绩已确定），低可信度项则用教师确认后的结果。
    """
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, grade1, final_items, status, review_status FROM submissions WHERE task_id = ?",
            (task_id,),
        ).fetchall()

        released = 0
        for row in rows:
            status = row["status"]
            if status == "passed":
                final = row["final_items"]
                if not final or final == "[]":
                    final = json.dumps(json.loads(row["grade1"] or "{}").get("items", []), ensure_ascii=False)
                conn.execute(
                    "UPDATE submissions SET final_items = ?, released = 1 WHERE id = ?",
                    (final, row["id"]),
                )
                released += 1
            elif status == "low_confidence" and row["review_status"] == "reviewed":
                conn.execute("UPDATE submissions SET released = 1 WHERE id = ?", (row["id"],))
                released += 1

    return {"released": released}
