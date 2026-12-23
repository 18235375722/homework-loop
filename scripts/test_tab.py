"""验证标签页与登录 Cookie 的绑定，仅使用临时数据库。"""
import unittest

import test_classroom
from server import db


class TabSession(unittest.TestCase):
    setUp = test_classroom.Classroom.setUp
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit

    def login(self, name):
        reply = self.student.post("/api/login", json={
            "client": "tab", "role": "student", "username": name, "password": "test001"
        })
        self.assertTrue(reply.json()["ok"])
        self.assertIn("httponly", reply.headers["set-cookie"].lower())
        return {"X-Zhiya-Tab": reply.json()["tab"]}

    def test_refresh_and_reopen(self):
        sid, _ = self.submit()
        headers = self.login("01")
        self.assertEqual(self.student.get("/").status_code, 200)
        self.assertEqual(self.student.get("/tab.js").status_code, 200)
        for path in ("/api/state", f"/api/subs/{sid}", "/api/agent/config", "/api/wrongbook"):
            self.assertEqual(self.student.get(path).status_code, 401)
            self.assertEqual(self.student.get(path, headers=headers).status_code, 200)
        self.assertEqual(self.student.get("/uploads/0.jpg").status_code, 401)
        self.assertTrue(self.student.get("/api/health").json()["db"])
        self.student.post("/api/logout", headers=headers).raise_for_status()
        self.assertEqual(self.student.get("/api/state", headers=headers).status_code, 401)

    def test_different_account_and_relogin(self):
        first = self.login("01")
        second = self.login("02")
        self.assertEqual(self.student.get("/api/state", headers=first).status_code, 401)
        self.assertEqual(self.student.post("/api/logout", headers=first).status_code, 401)
        self.assertEqual(self.student.get("/api/state", headers=second).json()["username"], "02")
        third = self.login("02")
        self.assertNotEqual(second, third)
        self.assertEqual(self.student.get("/api/state", headers=second).status_code, 401)
        self.assertEqual(self.student.get("/api/state", headers=third).status_code, 200)

    def test_teacher_resources(self):
        token = db.create_session(1, tab_bound=True)
        browser = self.app.app
        from fastapi.testclient import TestClient
        with TestClient(browser) as client:
            client.cookies.set("sid", token)
            headers = {"X-Zhiya-Tab": self.app.tab_key(token)}
            self.assertEqual(client.get("/api/state", headers=headers).status_code, 200)
            self.assertEqual(client.get("/api/handout").status_code, 401)
            self.assertEqual(client.get("/api/handout", headers=headers).status_code, 200)
            self.assertEqual(client.get("/api/lesson/1/slides.pptx").status_code, 401)


if __name__ == "__main__":
    unittest.main()
