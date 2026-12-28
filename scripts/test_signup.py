"""班主任自助开班与原有班级的隔离。所有写入均落在临时库。"""
import unittest
from contextlib import closing

from fastapi.testclient import TestClient
import test_classroom
from server import db


class Signup(unittest.TestCase):
    setUp = test_classroom.Classroom.setUp
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit
    data = dict(username="test_head", password="signup-pass", name="王老师", classroom="原班级")

    def register(self, **fields):
        client = TestClient(self.app.app)
        self.addCleanup(client.close)
        response = client.post("/api/register", json={**self.data, **fields})
        response.raise_for_status()
        return client

    def test_classes_and_staff(self):
        sid, _ = self.submit()
        new = self.register(role="student", class_id=1, teaches="语文")
        peer = self.register(username="another_head")
        db.init()
        state = new.get("/api/state").json()
        view = state["view"]
        rid = view["room"]
        self.assertTrue(view["admin"])
        self.assertNotEqual(rid, 1)
        self.assertEqual(view["classes"], [{"id":rid,"name":"原班级"}])
        self.assertFalse(state["tasks"] or state["students"] or state["models"])
        self.assertEqual(new.post("/api/models",json={}).status_code,403)
        self.assertEqual(new.get(f"/api/subs/{sid}").status_code,404)
        self.assertEqual(new.get(f"/api/mentor/{self.tid}").status_code,404)
        self.assertEqual(new.get("/uploads/0.jpg").status_code,403)
        self.assertFalse(new.post("/api/students/reset",json=dict(username="01")).json()["ok"])
        self.assertTrue(new.post("/api/students",json=dict(username="my01",name="新同学",password="mypass")).json()["ok"])
        self.assertTrue(new.post("/api/teachers",json=dict(username="myteach",name="任老师",
                             subject="历史",password="myteachpass")).json()["ok"])
        other = TestClient(self.app.app)
        self.addCleanup(other.close)
        other.post("/api/login",json=dict(role="teacher",username="myteach",password="myteachpass")).raise_for_status()
        task = new.post("/api/tasks",data=dict(title="小测",subject="历史")).json()["task"]
        self.assertEqual(other.get("/api/state").json()["task"]["id"],task["id"])
        for client in (self.teacher, peer):
            v = client.get("/api/state").json()["view"]
            self.assertNotIn(rid,[r["id"] for r in v["classes"]])
            self.assertNotIn("历史",v["subjects"])
            self.assertFalse(v["teachers"])
            self.assertEqual(client.post("/api/room",json={"room":rid}).status_code,403)
            self.assertEqual(client.get("/api/state?task_id="+str(task["id"])).status_code,404)
        for client in (new,other):
            self.assertEqual(client.post("/api/room",json={"room":1}).status_code,403)
            self.assertEqual(len(client.get("/api/state").json()["students"]),1)
        with closing(db.conn(False)) as c,c:
            c.execute("UPDATE sessions SET selected_class=1 WHERE token=?", (new.cookies.get("sid"),))
        self.assertEqual(new.get("/api/state").status_code,401)

    def test_validation_and_relogin(self):
        for invalid in (dict(name=" "),dict(username="a"),dict(password="short"),dict(classroom="<b>")):
            self.assertEqual(self.student.post("/api/register",json={**self.data,**invalid}).status_code,400)
        client = TestClient(self.app.app)
        self.addCleanup(client.close)
        response = client.post("/api/register",json=dict(self.data,client="tab"))
        self.assertIn("httponly",response.headers["set-cookie"].lower())
        headers = {"X-Zhiya-Tab":response.json()["tab"]}
        self.assertEqual(client.get("/api/state").status_code,401)
        uid = client.get("/api/state",headers=headers).json()["teacherId"]
        client.post("/api/logout",headers=headers).raise_for_status()
        self.assertEqual(client.post("/api/register",json=self.data).status_code,409)
        with closing(db.conn(False)) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM classrooms").fetchone()[0],2)
            self.assertTrue(c.execute("SELECT pwd FROM users WHERE id=?",(uid,)).fetchone()[0].startswith("pbkdf2$"))
        client.post("/api/login",json=dict(self.data,role="teacher")).raise_for_status()
        self.assertEqual(client.get("/api/state").json()["teacherId"],uid)
        for url in ("/ui.css","/ui.js"):
            client.get(url).raise_for_status()


if __name__=="__main__":
    unittest.main()
