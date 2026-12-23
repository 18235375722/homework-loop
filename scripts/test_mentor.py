"""小萌芽端到端回归，临时数据，不请求外部服务。"""
import json
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

import test_classroom
from scripts.seed_room import seed
from server import db, grader, mentor, agent


class Mentor(unittest.TestCase):
    setUp = test_classroom.Classroom.setUp
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit

    def result(self,tid):
        for _ in range(80):
            r=self.teacher.get(f"/api/mentor/{tid}").json()
            if r["deck"]["state"]!="working":
                return r
            time.sleep(.05)
        self.fail("仍在生成")

    def prepare(self,tid):
        url=f"/api/mentor/{tid}"
        r=self.teacher.get(url).json()
        self.assertEqual(r["final"],40)
        self.assertEqual(len(r["people"]),40)
        self.assertGreater(r["priority"],0)
        self.assertEqual(r["history"],1)
        self.assertGreater(r["repeat"],0)
        change=r["points"][0]["trend"]
        self.assertEqual(change["n"],40)
        self.assertEqual(change["now"]-change["before"],change["slipped"]-change["improved"])
        body={"fingerprint":r["fingerprint"]}
        self.teacher.post(url+"/prepare",json=body).raise_for_status()
        result=self.result(tid)["deck"]
        self.assertEqual(result["state"],"ready")
        lid=result["id"]
        self.assertEqual(self.teacher.post(url+"/prepare",json=body).json()["id"],lid)
        return lid

    def test_five_subjects(self):
        tasks=seed([db.hash_pwd("test-class")]*45)["tasks"]
        self.assertEqual(self.teacher.get("/api/mentor/"+str(tasks[-1])).status_code,404)
        self.teacher.post("/api/room",json={"room":2}).raise_for_status()
        for tid in tasks[-5:]:
            lid=self.prepare(tid)
            url=f"/api/lesson/{lid}"
            l=self.teacher.get(url).json()
            self.assertFalse(l["taught"])
            self.assertEqual(len(l["people"]),40)
            self.assertEqual(len(l["example"]["more"]),1)
            pages=self.teacher.get(url+"/slides").json()["pages"]
            self.assertGreaterEqual(len(pages),17)
            self.assertEqual(len(pages[1]["bars"]),2)
            ppt=self.teacher.get(url+"/slides.pptx")
            with ZipFile(BytesIO(ppt.content)) as deck:
                for name in deck.namelist():
                    ElementTree.fromstring(deck.read(name))
                data="".join(deck.read(k).decode() for k in deck.namelist())
                for person in l["people"]:
                    self.assertNotIn(person["name"],data)
                for card in l["cards"][3:]:
                    self.assertNotIn(card["q"],data)
                self.assertIn("本班的学习地图",data)
                self.assertIn("notesSlide",data)
        student=self.client(l["people"][0]["uid"])
        self.assertFalse(any(r["lesson"]==lid for r in student.get("/api/growth").json()["tasks"]))
        self.teacher.post(url+"/start").raise_for_status()
        self.assertEqual(self.teacher.post(url+"/start").status_code,409)
        student.post(f"/api/growth/{lid}",json=dict(step=0,answer="错误",confidence="sure")).raise_for_status()
        brief=self.teacher.get(f"/api/mentor/{tid}").json()
        p=next(p for p in brief["people"] if p["uid"]==l["people"][0]["uid"])
        signal=next(s for s in p["signals"] if s["lid"]==lid)
        self.assertEqual(signal["signal"],"自信答错")
        self.assertEqual(signal["due"],str(date.today()+timedelta(days=1)))
        self.assertTrue(p["priority"])
        self.assertEqual(student.get(f"/api/mentor/{tid}").status_code,403)

    def test_snapshot_and_access(self):
        tid=self.tid
        url=f"/api/mentor/{tid}"
        self.submit(0)
        self.submit(0,status="check")
        self.submit(1,pending=True)
        r=self.teacher.get(url).json()
        self.assertEqual((r["total"],r["final"],r["waiting"]),(2,0,2))
        self.assertFalse(r["points"])
        self.assertEqual(self.teacher.post(url+"/prepare",json=r).status_code,409)
        self.assertEqual(self.student.post(url+"/prepare",json=r).status_code,403)
        self.assertEqual(self.student.post(url+"/auto",json={"enabled":True}).status_code,403)
        self.submit(0)
        self.assertEqual(self.teacher.post(url+"/prepare",json=r).status_code,409)
        self.assertIn("教学建议",agent._run_tool("teacher",1,"","teaching_brief",{"task_id":tid}))
        self.assertIsInstance(agent._run_tool("student",2,"","teaching_brief",{}),str)
        self.teacher.post("/api/room",json=dict(room=1,subject="物理")).raise_for_status()
        self.assertEqual(self.teacher.get(url).status_code,404)
        self.assertEqual(self.teacher.post(url+"/prepare",json=r).status_code,404)

    def test_auto_waits_and_reuses(self):
        self.submit()
        tid=self.tid
        url=f"/api/mentor/{tid}"
        self.teacher.post(url+"/auto",json={"enabled":True}).raise_for_status()
        mentor.automatic()
        self.assertEqual(self.result(tid)["deck"]["state"],"idle")
        self.submit(1)
        generated=json.dumps(dict(sections=[dict(stem="另一道例题",answer="4",guide="代入检验")],
                                  cards=[dict(q=f"计算 {i} + 3",a=str(i+3)) for i in range(5)]))
        with patch.object(grader,"_post",return_value=generated) as call:
            mentor.automatic()
            r=self.result(tid)
            self.assertEqual(r["deck"]["state"],"ready")
            self.assertFalse(r["auto"])
            mentor.automatic()
            self.assertEqual(call.call_count,1)
            self.assertNotIn("同名学生",str(call.call_args))
        with closing(db.conn()) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM lessons").fetchone()[0],1)
        self.assertTrue(self.teacher.get(f"/api/lesson/{r['deck']['id']}").json()["example"]["generated"])
        self.submit(1,status="check")
        self.assertEqual(self.teacher.post(f"/api/lesson/{r['deck']['id']}/start").status_code,409)


if __name__=="__main__":
    unittest.main()
