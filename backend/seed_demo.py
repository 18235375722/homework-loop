"""生成演示数据：一份带真实判定结果的班级小测。

用法：
    python -m backend.seed_demo

会创建一个提交码为 MATH3C 的任务，并模拟 12 名学生提交：
  · 7 份走「直接通过」（其中一部分先释放、一部分待释放）
  · 3 份走「低可信度退回」（其中 1 份已由教师复核）
  · 2 份走「不可识别退回」（一份学生端被拦、一份教师代传）
"""

import json
import os
import struct
import zlib

from . import config, db
from .services import pipeline

DEMO_CODE = "MATH3C"
DEMO_TITLE = "高一(3)班 数学 第 3 章 一元二次方程 课堂小测"
STUDENTS = [
    ("01", "王思远"), ("02", "李佳宁"), ("03", "张书豪"), ("04", "陈雨桐"),
    ("05", "刘博文"), ("06", "赵梓萱"), ("07", "孙浩然"), ("08", "周静宜"),
    ("09", "吴天宇"), ("10", "郑一诺"), ("11", "冯可欣"), ("12", "何嘉树"),
]


def _fake_png(seed: str, size: int = 600) -> bytes:
    """生成一张纯色 PNG 当占位原图（缩略图能显示出来，避免演示时全是破图）。

    用 md5 取色而不是内置 hash()：后者受 PYTHONHASHSEED 影响，会导致每次运行
    生成的文件体积不同，进而让 mock 质量分漂移。
    """
    import hashlib

    def h(salt: str) -> int:
        return int(hashlib.md5((seed + salt).encode("utf-8")).hexdigest()[:6], 16)

    r = min(255, h("r") % 120 + 60)
    g = min(255, h("g") % 120 + 90)
    b = min(255, h("b") % 120 + 140)
    raw = b"".join(b"\x00" + bytes([r, g, b]) * size for _ in range(size))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def seed() -> None:
    db.init_db()
    with db.get_conn() as conn:
        exist = conn.execute("SELECT id FROM tasks WHERE code = ?", (DEMO_CODE,)).fetchone()
        if exist:
            print(f"演示任务已存在（提交码 {DEMO_CODE}），跳过创建。")
            return
        cur = conn.execute(
            """INSERT INTO tasks (code, title, subject, deadline, question_count, created_at)
               VALUES (?,?,?,?,?,datetime('now','localtime'))""",
            (DEMO_CODE, DEMO_TITLE, "数学", "2026-12-05 18:00", 8),
        )
        task_id = cur.lastrowid

    created = []
    for i, (no, name) in enumerate(STUDENTS):
        png = _fake_png(f"{no}-{name}") if i % 4 != 3 else _fake_png(f"{no}-blur", 240)
        user_text = ""
        if i % 4 == 3:
            user_text = "第1题 x=3；第2题 (x-2)²=5；第3题两根为 5 和 -1 ……（文字作答）"
        res = pipeline.ingest(
            task_id=task_id,
            student_name=name,
            student_no=no,
            source="teacher" if i in (10, 11) else "student",
            image_bytes=png if not user_text else None,
            filename=f"{no}_{name}.png",
            text_answer=user_text,
            # 演示用：给这几位同学人为制造两轮批改分歧，保证「低可信度退回」区有样本
            force_conflict={"02": [3], "03": [6], "07": [1, 5], "09": [2]}.get(no),
        )
        created.append(res)

    # 复核掉除最后一条外的低可信度作业，留一条给演示时现场操作
    low_items = [r for r in created if r["status"] == "low_confidence"]
    for res in low_items[:-1]:
        qno = res["conflicts"][0]
        pipeline.review_submission(res["id"], [{"qno": qno, "teacher_correct": True}], "confirm")

    # 先释放一次，模拟"教师已经点过释放"
    pipeline.release_task(task_id)

    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT status, count(*) n FROM submissions WHERE task_id=? GROUP BY status", (task_id,)
        ).fetchall()
    print("演示数据已生成：提交码", DEMO_CODE)
    for r in rows:
        print(f"  {r['status']}: {r['n']}")


if __name__ == "__main__":
    os.environ.setdefault("DB_PATH", config.DB_PATH)
    seed()
