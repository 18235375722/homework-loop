"""课堂回归测试。始终在临时目录建库，禁用外部批改服务。"""
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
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

    def test_upgrade(self):
        self.submit()
        with closing(sqlite3.connect(db.DB_PATH)) as conn, conn:
            conn.execute("ALTER TABLE items DROP COLUMN mastered")
        db.init()
        db.init()
        self.assertFalse(db.wrong_book(self.users[0]["id"])[0]["wrongs"][0]["mastered"])


if __name__ == "__main__":
    unittest.main()
