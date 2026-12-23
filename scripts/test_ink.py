"""临时库验证批注隔离、版本冲突、原卷不变与原位核定响应。"""
import unittest
from contextlib import closing

import test_classroom
from server import db


class Ink(unittest.TestCase):
    setUp = test_classroom.Classroom.setUp
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit

    def start_sheet(self):
        self.sid, self.iid = self.submit(status="check")
        self.url = f"/api/subs/{self.sid}/ink"
        self.mark = dict(color="red", width=6, points=[1, 2, 500, 9999, 10000, 0])
        data = self.teacher.get(self.url).json()
        self.payload = dict(rev=data["rev"], key=data["key"], marks=[self.mark])

    def test_isolation_and_revision(self):
        self.start_sheet()
        self.assertEqual(self.student.post(self.url, json=self.payload).status_code, 403)
        self.assertEqual(self.client(self.users[1]["id"]).get(self.url).status_code, 404)
        self.assertEqual(self.teacher.post(self.url, json=self.payload).json()["rev"], 1)
        self.assertEqual(self.teacher.post(self.url, json=self.payload).status_code, 409)
        db.init()
        read = self.student.get(self.url).json()
        self.assertEqual(read["paper"], {"photo": "0.jpg"})
        self.assertEqual(read["marks"], [self.mark])
        self.assertTrue(self.student.get("/api/state").json()["subs"][0]["has_ink"])
        self.assertEqual(db.sub_detail(self.sid)["score"], 50)
        with closing(db.conn()) as c, c:
            c.execute("UPDATE sessions SET selected_subject='物理' WHERE uid=1")
        self.assertEqual(self.teacher.get(self.url).status_code, 404)
        self.assertEqual(self.teacher.post(self.url, json=self.payload).status_code, 404)

    def test_text_sheet_and_fix(self):
        self.start_sheet()
        with closing(db.conn()) as c, c:
            c.execute("UPDATE subs SET photo='' WHERE id=?", (self.sid,))
            c.execute("UPDATE tasks SET paper=? WHERE id=?", ('["题一","题二"]', self.tid))
        data = self.teacher.get(self.url).json()
        self.payload["key"] = data["key"]
        self.assertEqual(self.teacher.post(self.url, json=self.payload).status_code, 200)
        sub = self.teacher.post(f"/api/items/{self.iid}/fix", json={"correct": True}).json()["sub"]
        self.assertEqual(sub["score"], 100)
        self.assertTrue(sub["events"])
        self.assertEqual(sub["questions"][1], "题二")
        self.assertTrue(sub["has_ink"])
        self.teacher.post(f"/api/items/{self.iid}/del").raise_for_status()
        self.assertEqual(self.student.get(self.url).json()["paper"], data["paper"])
        self.assertTrue(db.del_sub(self.sid))
        with closing(db.conn()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM sheet_ink").fetchone()[0], 0)

    def test_invalid_and_clear(self):
        self.start_sheet()
        for mark in [dict(self.mark, color="<script>"), dict(self.mark, width=20),
                     dict(self.mark, points=[0, 0, 1, -1]), dict(self.mark, points=[1]*120002)]:
            self.assertEqual(self.teacher.post(self.url, json=dict(self.payload, marks=[mark])).status_code, 400)
        self.teacher.post(self.url, json=self.payload).raise_for_status()
        self.teacher.post(self.url, json=dict(self.payload, rev=1, marks=[])).raise_for_status()
        self.assertFalse(db.sub_detail(self.sid)["has_ink"])
        self.assertEqual(self.teacher.post(self.url, json=self.payload).status_code, 409)


if __name__ == "__main__":
    unittest.main()
