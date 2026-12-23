"""临时库测试逐人、逐份、逐类草稿的恢复与发布。"""
import unittest
from contextlib import closing
from uuid import uuid4

import test_classroom
from server import db


class ReviewDrafts(unittest.TestCase):
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit

    def setUp(self):
        test_classroom.Classroom.setUp(self)
        self.sid, self.iid = self.submit()
        self.sub = f"/api/subs/{self.sid}"
        self.summary = self.sub + "/drafts/summary"
        self.ink = self.sub + "/drafts/ink"
        self.marks = [dict(points=[0, 12, 8000, 3000], width=6, color="red")]

    def meta(self, kind, user=None):
        client = user or self.teacher
        if kind == "summary":
            return client.get(self.sub).json()["sub"]["draft"]
        return client.get(self.sub + "/ink").json()["draft"]

    def packet(self, meta, value=None, op="save"):
        return dict(op=op, value=value, source=meta["source"], expected=[meta["version"]], version=uuid4().hex)

    def test_isolation_restore_and_publish(self):
        text = self.packet(self.meta("summary"), "再检查移项。")
        pen = self.packet(self.meta("ink"), self.marks)
        for path, data in [(self.ink, pen), (self.summary, text)]:
            self.assertEqual(self.student.post(path, json=data).status_code, 403)
            self.teacher.post(path, json=data).raise_for_status()
            self.teacher.post(path, json=data).raise_for_status()
        db.init()
        self.teacher = self.client(1)
        self.assertEqual(len(self.teacher.get("/api/state").json()["drafts"]), 2)
        self.assertNotIn("drafts", self.student.get("/api/state").json())
        self.assertNotIn("draft", self.student.get(self.sub).json()["sub"])
        self.assertNotIn("draft", self.student.get(self.sub+"/ink").json())
        self.assertFalse(self.student.get(self.sub+"/ink").json()["marks"])
        self.assertEqual(self.student.get(self.sub).json()["sub"]["summary"], "")
        for kind, path, data in [("ink",self.ink,pen),("summary",self.summary,text)]:
            meta = self.meta(kind)
            self.assertEqual(meta["value"], data["value"])
            self.teacher.post(path, json=self.packet(meta, op="publish")).raise_for_status()
            self.assertEqual(self.teacher.post(path, json=data).status_code, 409)
        self.assertEqual(self.student.get(self.sub).json()["sub"]["summary"], text["value"])
        self.assertEqual(self.student.get(self.sub+"/ink").json()["marks"], self.marks)
        self.assertFalse(self.teacher.get("/api/state").json()["drafts"])

    def test_stale_writer_and_discard(self):
        initial = self.meta("summary")
        one = self.packet(initial,"第一版")
        self.teacher.post(self.summary, json=one).raise_for_status()
        other = self.packet(initial,"第二版")
        self.assertEqual(self.teacher.post(self.summary, json=other).status_code, 409)
        other["expected"].append(one["version"])
        self.teacher.post(self.summary, json=other).raise_for_status()
        self.assertEqual(self.teacher.post(self.summary, json=one).status_code, 409)
        meta = self.meta("summary")
        self.assertEqual(meta["value"],"第二版")
        self.teacher.post(self.summary, json=self.packet(meta, op="discard")).raise_for_status()
        self.assertNotIn("value",self.meta("summary"))
        self.assertEqual(self.teacher.post(self.summary, json=other).status_code, 409)

    def test_teachers_and_deleted_submission(self):
        db.add_user("teacher","other","任课老师","test002","数学")
        with closing(db.conn()) as c:
            uid = c.execute("SELECT id FROM users WHERE username='other'").fetchone()[0]
        other = self.client(uid)
        self.teacher.post(self.summary, json=self.packet(self.meta("summary"),"草稿A")).raise_for_status()
        self.assertNotIn("value",self.meta("summary", other))
        self.assertFalse(other.get("/api/state").json()["drafts"])
        other.post(self.summary, json=self.packet(self.meta("summary",other),"定稿B")).raise_for_status()
        other.post(self.summary, json=self.packet(self.meta("summary",other),op="publish")).raise_for_status()
        mine = self.meta("summary")
        self.assertTrue(mine["outdated"])
        self.assertEqual(mine["value"], "草稿A")
        self.assertEqual(self.teacher.post(self.summary,json=self.packet(mine,op="publish")).status_code,409)
        self.assertEqual(self.student.get(self.sub).json()["sub"]["summary"],"定稿B")
        db.del_sub(self.sid)
        with closing(db.conn()) as c:
            self.assertFalse(c.execute("SELECT 1 FROM review_drafts").fetchone())

    def test_scope_and_limits(self):
        self.assertEqual(self.teacher.post(self.ink,json=self.packet(self.meta("ink"),["bad"])).status_code,400)
        self.assertEqual(self.teacher.post(self.summary,json=self.packet(self.meta("summary"),"超"*1001)).status_code,400)
        text = self.packet(self.meta("summary"),"评语")
        with closing(db.conn()) as c, c:
            c.execute("UPDATE sessions SET selected_subject='物理' WHERE uid=1")
        self.assertEqual(self.teacher.post(self.summary,json=text).status_code,404)


if __name__ == "__main__":
    unittest.main()
