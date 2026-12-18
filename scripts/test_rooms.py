"""班级、学科及模拟题库回归检查。"""
import unittest
from contextlib import closing

import test_classroom
from server import db
from scripts.seed_room import seed


class Rooms(unittest.TestCase):
    setUp=test_classroom.Classroom.setUp
    client=test_classroom.Classroom.client
    submit=test_classroom.Classroom.submit

    def test_rooms(self):
        sid,iid=self.submit()
        db.add_user("student","260201","已有学号","different")
        hashes=[db.hash_pwd("just-a-test")]*45
        seeded=seed(hashes)
        self.assertEqual(seeded["accounts"][5][2],"260202")
        with self.assertRaises(RuntimeError):
            seed(hashes)
        db.init()
        def state(client):
            return client.get("/api/state").json()
        self.assertEqual(len(state(self.teacher)["students"]),3)
        self.assertEqual(len(state(self.student)["tasks"]),1)
        self.assertEqual(self.student.post("/api/room",json={"room":2}).status_code,403)
        self.assertTrue(self.teacher.post("/api/room",json={"room":2}).json()["ok"])
        second=state(self.teacher)
        self.assertEqual(len(second["students"]),40)
        self.assertEqual(len(second["tasks"]),10)
        self.assertEqual(self.teacher.get(f"/api/subs/{sid}").status_code,404)
        self.assertEqual(self.teacher.post(f"/api/items/{iid}/fix",json={"correct":True}).status_code,404)
        self.assertEqual(self.teacher.post(f"/api/subs/{sid}/summary",json={"text":"x"}).status_code,404)
        self.assertFalse(self.teacher.post("/api/students/reset",json={"username":"01"}).json()["ok"])
        with closing(db.conn()) as c:
            ids=[r[0] for r in c.execute("SELECT id FROM users WHERE teaches!='' ORDER BY id")]
        for i,uid in enumerate(ids):
            t=self.client(uid)
            sub=state(t)
            self.assertEqual(len(sub["tasks"]),2)
            self.assertEqual({r["subject"] for r in sub["tasks"]},{seeded["accounts"][i][1]})
            self.assertEqual(t.post("/api/students",json={}).status_code,403)
            self.assertEqual(t.post("/api/teachers",json={}).status_code,403)
            self.assertEqual(t.post("/api/room",json={"room":1,"subject":"越权"}).status_code,403)
            other=seeded["tasks"][(i+1)%5]
            self.assertEqual(t.get(f"/api/studio/{other}").status_code,404)
            self.assertEqual(t.get(f"/api/lesson/{(i+1)%5+1}").status_code,404)
            self.assertEqual(t.post("/api/submit",data=dict(task_id=other,student_id=second["students"][0]["uid"],text="x")).json()["ok"],False)
            self.assertEqual(t.get("/api/class").json()["total_subs"],80)
            self.assertEqual(len(t.get("/api/students/"+str(second["students"][0]["uid"])).json()["subs"]),2)
            for r in sub["tasks"]:
                d=t.get("/api/studio/"+str(r["id"])).json()
                self.assertEqual((len(d["people"]),len(d["lessons"])),(40,1))
                self.assertEqual(d["week"]["subs"],40)
                self.assertIn("讲评重点",t.get("/api/handout?task_id="+str(r["id"])).text)
            self.assertTrue(t.post("/api/room",json={"room":1}).json()["ok"])
            self.assertEqual(len(state(t)["students"]),3)
            self.assertEqual(len(state(t)["tasks"]),1 if i==4 else 0)
            self.assertEqual(t.get(f"/api/subs/{sid}").status_code,200 if i==4 else 404)
            self.assertTrue(t.post("/api/password",json={"old":"just-a-test","new":"newpassword"}).json()["ok"])
        s=self.client(second["students"][0]["uid"])
        self.assertEqual(len(state(s)["tasks"]),10)
        self.assertEqual(len(s.get("/api/growth").json()["tasks"]),10)
        self.assertEqual(s.get(f"/api/subs/{sid}").status_code,404)
        self.assertEqual(s.get("/api/students").status_code,403)
        self.assertNotIn("answer_text",state(s)["task"])


if __name__=="__main__":
    unittest.main()
