"""课堂回归测试。始终在临时目录建库，禁用外部批改服务。"""
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import db, grader


class Classroom(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = patch.multiple(db, DB_PATH=root / "app.db", UPLOADS=root)
        paths.start()
        self.addCleanup(paths.stop)
        service = patch.object(grader, "_post", side_effect=grader.GraderError("offline"))
        service.start()
        self.addCleanup(service.stop)
        from server import app
        self.app = app
        db.init()
        self.tid = db.add_task("小测 <一>", "数学", "", "答案不公开", "答案照片.jpg")
        for no in ("01", "02"):
            db.add_user("student", no, "同名学生", "test001")
        self.users = db.students()
        self.teacher = self.client(1)
        self.student = self.client(self.users[0]["id"])

    def client(self, uid):
        client = TestClient(self.app.app)
        client.cookies.set("sid", db.create_session(uid))
        self.addCleanup(client.close)
        return client

    def submit(self, index=0, score=50, status="ok", pending=False):
        u = self.users[index]
        sid = db.add_sub(self.tid, u["id"], u["username"], u["name"], f"{index}.jpg", 90, "")
        db.add_items(sid, [
            {"no": str(i), "correct": i == 2, "point": "函数", "error_type": "<错因>",
             "confidence": 0.5 if i == 1 and status == "check" else 0.9}
            for i in (1, 2)
        ])
        db.set_sub_result(sid, status, score, "", "")
        if pending:
            db.set_verify(sid, "pending")
        return sid, db.sub_detail(sid)["items"][0]["id"]

    def test_distribution(self):
        raw = [{"id": i, "uid": i, "status": "ok", "attempt": 1, "verify": "", "score": score}
               for i, score in enumerate([0, 59, 60, 69, 70, 79, 80, 89, 90, 100])]
        with patch.object(db, "list_subs", return_value=raw):
            st = self.app.build_stats(self.tid)
        self.assertEqual(list(st["dist"].values()), [2] * 5)
        self.assertEqual(st["pass_rate"], 80)

    def test_final_only(self):
        self.submit(score=85)
        self.submit(status="check")
        self.submit(1, pending=True)
        st = self.app.build_stats(self.tid)
        self.assertEqual((st["count"], st["pending"]), (0, 2))
        self.assertIn("还没有已定稿", self.teacher.get("/api/handout").text)
        self.submit(score=60)
        self.submit(status="blur")
        st = self.app.build_stats(self.tid)
        self.assertEqual((st["avg"], st["count"], st["pending"]), (60, 1, 1))

    def test_handout(self):
        _, iid = self.submit()
        self.submit(1)
        db.set_handout(self.tid, "<p>班级概况 旧缓存</p>", 2)
        with patch.object(grader, "make_handout", wraps=grader.make_handout) as generate:
            anon = self.teacher.get("/api/handout").text
            self.assertIn("2 人出错", anon)
            self.assertIn("&lt;错因&gt;", anon)
            self.assertNotIn("同名学生", anon)
            self.assertNotIn("旧缓存", anon)
            self.assertIn("同名学生", self.teacher.get("/api/handout?named=1").text)
            self.assertEqual(generate.call_count, 1)
            self.teacher.post(f"/api/items/{iid}/fix", json={"correct": True})
            self.assertIn("75.0", self.teacher.get("/api/handout").text)
            self.assertEqual(generate.call_count, 2)
            self.teacher.get("/api/handout?force=1")
            self.assertEqual(generate.call_count, 3)

    def test_isolation(self):
        _, iid = self.submit(1)
        (db.UPLOADS / "1.jpg").write_bytes(b"test")
        self.assertEqual(self.student.get("/uploads/1.jpg").status_code, 403)
        self.assertEqual(self.teacher.get("/uploads/1.jpg").status_code, 200)
        self.assertEqual(self.client(self.users[1]["id"]).get("/uploads/1.jpg").status_code, 200)
        self.assertNotIn("答案不公开", self.student.get("/api/state").text)
        self.assertEqual(self.student.post("/api/tasks", data={"title": "test"}).status_code, 403)
        self.assertEqual(self.student.get("/api/handout?named=1").status_code, 403)
        self.assertEqual(self.student.get("/api/wrongbook?uid=3").json()["student"]["wrong"], 0)
        url = f"/api/items/{iid}/mastery"
        self.assertEqual(self.student.post(url, json={"mastered": True}).status_code, 409)
        self.assertEqual(self.teacher.post(url, json={"mastered": True}).status_code, 403)

    def test_self_review(self):
        sid, iid = self.submit(status="check")
        url = f"/api/items/{iid}/mastery"
        self.assertEqual(self.student.post(url, json={"mastered": True}).status_code, 409)
        db.fix_item(iid, False)
        for value in (True, False):
            self.assertTrue(self.student.post(url, json={"mastered": value}).json()["ok"])
            w = self.student.get("/api/wrongbook").json()["student"]["wrongs"][0]
            self.assertEqual((w["subject"], w["mastered"], w["need_review"]), ("数学", value, False))
            self.assertEqual(db.sub_detail(sid)["score"], 50)

    def test_verify_after_fix(self):
        sid, iid = self.submit(pending=True)
        db.fix_item(iid, True)
        db.apply_verify(sid, [{"no": "1", "correct": False}, {"no": "2", "correct": True}], "check", 50, "")
        sub = db.sub_detail(sid)
        self.assertEqual((sub["score"], sub["status"], sub["verify"]), (100, "ok", ""))
        self.assertTrue(sub["items"][0]["fixed"])

    def test_submission_history(self):
        # 从实际提交和队列开始，只有外部判读使用固定结果。
        other = db.add_task("单词", "英语", "", "", "")
        def upload(tid, answer, correct, photo=False):
            item = dict(no="1", point="单词" if tid == other else "加法", answer=answer,
                        correct_answer="took" if tid == other else "4",
                        stem="" if correct else "填空" if tid == other else "2+2=?",
                        correct=correct, confidence=.9)
            result = dict(items=[item], summary="")
            data = dict(task_id=tid)
            if not photo:
                data["text"] = answer
            with patch.object(self.app, "_kick"):
                resp = self.student.post("/api/submit", data=data,
                    files={"photo": ("x.jpg", b"\xff\xd8\xffstub")} if photo else None).json()
            self.assertTrue(resp["ok"])
            with patch.object(self.app, "_workers", 1), \
                 patch.object(grader, "grade_primary", return_value=(result, {"verify_model": True})), \
                 patch.object(grader, "grade_verify", return_value=result):
                self.app._drain()
            return resp["sid"]

        first = upload(self.tid, "3", False, True)
        second = upload(self.tid, "5", False)
        upload(self.tid, "4", True)
        last = upload(other, "take", False)
        book = self.student.get("/api/wrongbook").json()["student"]
        self.assertEqual((book["assignments"], book["submissions"], book["wrong"]), (2, 4, 3))
        self.assertEqual([(w["sub_id"], w["answer"], w["attempt"], w["corrected"]) for w in book["wrongs"]],
                         [(last, "take", 1, False), (second, "5", 2, True), (first, "3", 1, True)])
        self.assertTrue(book["wrongs"][-1]["photo"])
        self.assertEqual(book["wrongs"][-1]["error_type"], "未分类")
        tutor = db.add_user("teacher", "math_teacher", "任课教师", "tmp-teacher", teaches="数学")
        self.assertTrue(tutor[0])
        with closing(db.conn()) as c:
            teacher_id = c.execute("SELECT id FROM users WHERE username='math_teacher'").fetchone()[0]
        uid = self.users[0]["id"]
        self.assertEqual(self.teacher.get(f"/api/wrongbook?uid={uid}").json()["student"], book)
        math = self.client(teacher_id).get(f"/api/wrongbook?uid={uid}").json()["student"]
        self.assertEqual([w["sub_id"] for w in math["wrongs"]], [second, first])
        person = next(p for p in self.teacher.get("/api/class").json()["students"] if p["uid"] == uid)
        self.assertEqual((person["book_count"], person["attempts"]), (3, 4))
        self.assertEqual(self.app.build_stats(self.tid)["avg"], 100)
        growth = self.student.get("/api/growth").json()
        self.assertEqual(growth["tasks"], [])
        self.assertEqual([q["mistakes"] for q in growth["personal"]["cards"]], [1, 2])
        self.assertEqual(self.client(self.users[1]["id"]).get("/api/wrongbook").json()["student"]["wrong"], 0)

    def test_partial_confirmation(self):
        self.submit()
        sid, pending = self.submit(status="check")
        db.add_items(sid, [dict(no="3", point="除法", correct=False, confidence=.6, correct_answer="2")])
        latest = self.student.get("/api/wrongbook").json()["student"]
        self.assertEqual((latest["wrong"], latest["waiting"]), (2, 1))
        self.assertEqual([w["no"] for w in latest["wrongs"]], ["3", "1"])
        self.assertEqual(self.student.post(f"/api/items/{pending}/similar", json={}).status_code, 409)
        iid = latest["wrongs"][0]["id"]
        self.assertTrue(self.student.post(f"/api/items/{iid}/mastery", json={"mastered": True}).json()["ok"])
        self.teacher.post(f"/api/items/{pending}/fix", json={"correct": False})
        self.assertEqual(self.student.get("/api/wrongbook").json()["student"]["wrong"], 3)
        self.teacher.post(f"/api/items/{iid}/fix", json={"correct": True})
        self.assertEqual(self.student.get("/api/wrongbook").json()["student"]["wrong"], 2)
        self.submit(pending=True)
        self.submit(status="error")
        self.submit(status="blur")
        book = self.student.get("/api/wrongbook").json()["student"]
        self.assertEqual((book["wrong"], book["grading"], book["retry"]), (2, 1, 2))

    def test_personal_review(self):
        from server import studio
        def plan():
            return self.student.get("/api/growth").json()["personal"]
        self.assertEqual(plan()["cards"], [])
        sid, iid = self.submit(pending=True)
        self.assertEqual(plan()["cards"], [])
        db.set_verify(sid, "")
        initial = plan()
        day = initial["day"]
        self.assertEqual(initial["cards"][0]["id"], iid)
        self.assertNotIn("correct_answer", initial["cards"][0])
        url = f"/api/review/{iid}"
        self.assertEqual(self.teacher.post(url, json=dict(day=day)).status_code, 403)
        other = self.client(self.users[1]["id"])
        self.assertEqual(other.post(url, json=dict(day=day)).status_code, 409)
        self.assertEqual(self.student.post(url, json=dict(day="1999-10-10")).status_code, 409)
        self.assertEqual(self.student.post(url, json=dict(day=day, remembered=1)).status_code, 400)
        self.assertIn("reference", self.student.post(url, json=dict(day=day)).json())
        self.assertEqual(plan()["done"], 0)
        for i, card in enumerate(initial["cards"]):
            r = self.student.post(f"/api/review/{card['id']}", json=dict(day=day, remembered=bool(i)))
            self.assertEqual(r.json()["due"], (date.fromisoformat(day)+timedelta(days=3 if i else 1)).isoformat())
        self.assertEqual(self.student.post(url, json=dict(day=day, remembered=True)).status_code, 409)
        self.assertEqual((plan()["done"], plan()["cards"]), (2, []))
        self.assertEqual(db.sub_detail(sid)["score"], 50)
        with closing(db.conn()) as c:
            tomorrow = studio.personal_plan(c, self.users[0]["id"], date.fromisoformat(day)+timedelta(days=1))
            self.assertEqual([q["id"] for q in tomorrow["cards"]], [iid])
        db.fix_item(iid, True)
        self.assertEqual(self.student.get("/api/wrongbook").json()["student"]["wrong"], 0)
        self.assertEqual(plan()["cards"][0]["mistakes"], 0)

    def test_daily_limit(self):
        sid, _ = self.submit()
        db.add_items(sid, [dict(no=str(i), correct=False, confidence=.9) for i in range(3, 7)])
        plan = self.student.get("/api/growth").json()["personal"]
        self.assertEqual(len(plan["cards"]), 3)
        for _ in range(3):
            first = plan["cards"][0]
            self.assertTrue(first["mistakes"])
            plan = self.student.post(f"/api/review/{first['id']}",
                                     json=dict(day=plan["day"], remembered=True)).json()["personal"]
        self.assertEqual((plan["done"], plan["cards"]), (3, []))
        self.assertEqual(plan["due"], (date.fromisoformat(plan["day"])+timedelta(days=1)).isoformat())

    def test_upgrade(self):
        self.submit()
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("ALTER TABLE items DROP COLUMN mastered")
            conn.execute("ALTER TABLE items DROP COLUMN review_day")
            conn.execute("ALTER TABLE items DROP COLUMN review_due")
        db.init()
        db.init()
        self.assertFalse(db.wrong_book(self.users[0]["id"])[0]["wrongs"][0]["mastered"])
        self.assertEqual(len(self.student.get("/api/growth").json()["personal"]["cards"]), 2)


if __name__ == "__main__":
    unittest.main()
