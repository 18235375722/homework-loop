"""教师讲评流程集成测试，隔离数据库与批改服务。"""
import hashlib
import time
import unittest
from contextlib import closing
from datetime import date, timedelta
from unittest.mock import patch

import test_classroom
from server import db, grader, studio
from server.equivalence import equivalent


class Studio(unittest.TestCase):
    setUp = test_classroom.Classroom.setUp
    client = test_classroom.Classroom.client
    submit = test_classroom.Classroom.submit

    def desk(self):
        return self.teacher.get(f"/api/studio/{self.tid}").json()

    def test_equivalence(self):
        for a,b in [("1/2","0.5"), ("(x-2)²","x^2-4x+4"), ("2x=6","x=3"), ("-3²","-9")]:
            self.assertIs(equivalent(a,b), True)
        self.assertIs(equivalent("3/8","0.38"),False)
        for a in ("__import__('os')", "1/0", "x/x", "2^999", "xy", "x=1=2", "1/2x", "2 3"):
            self.assertIsNone(equivalent(a,"1"))
        raw = grader._parse_grade('{"items":[{"correct":"false","answer":0,"correct_answer":0}]}')
        self.assertEqual(raw["items"][0]["confidence"],0)
        self.assertEqual(raw["items"][0]["answer"],"0")

    def test_conflict_and_outage(self):
        for reason,expected in [("等价校验",False),("复核未完成",True),("字迹不清",False)]:
            sid=db.add_sub(self.tid,2,"01","同名学生","",98,"")
            item=dict(no="1",point="分数",answer="0.5",correct_answer="1/2",correct=expected,confidence=.9)
            if reason=="字迹不清":
                item.update(answer="无法识别",confidence=.12)
            with patch.object(grader,"grade_primary",return_value=({"items":[item],"summary":""},{"verify_model":expected})), patch.object(grader,"grade_verify",return_value=None):
                self.app._grade_job(sid,None,"","x","",None,"数学")
            result=db.sub_detail(sid)
            self.assertEqual(result["status"],"check")
            self.assertIn(reason,result["items"][0]["reason"])
            self.assertEqual(result["bounds"],dict(low=0,high=100,pending=1))
            self.assertIsNone(self.student.get(f"/api/subs/{sid}").json()["sub"]["items"][0]["correct"])
            self.assertEqual(self.desk()["people"],[])
            self.assertEqual(db.wrong_book(2),[])
        db.fix_item(result["items"][0]["id"], True, 1)
        self.assertEqual(len(self.desk()["people"]),1)

    def test_lesson(self):
        self.submit()
        self.submit(1)
        data=dict(point="函数",guide="看清条件",cards=[dict(q=f"求值{i}",a="1/2") for i in range(5)])
        url=f"/api/studio/{self.tid}/lesson"
        self.assertEqual(self.student.post(url,json=data).status_code,403)
        self.assertEqual(self.teacher.post(url,json={**data,"draft":True}).status_code,503)
        lid=self.teacher.post(url,json=data).json()["id"]
        url=f"/api/lesson/{lid}"
        self.assertEqual(self.student.get(url).status_code,403)
        self.assertEqual(self.student.get(f"/api/studio/{self.tid}").status_code,403)
        self.assertEqual(self.teacher.get("/api/growth").status_code,403)
        def tasks():
            return self.student.get("/api/growth").json()["tasks"]
        self.assertEqual(len(tasks()),1)
        self.assertNotIn("1/2",str(tasks()))
        today=date.today()
        for step,offset in enumerate((0,3,7)):
            with patch.object(studio,"date") as clock:
                clock.today.return_value=today+timedelta(days=offset)
                self.assertIn("q",tasks()[0])
                body=dict(step=step,answer="0.5",uid=3)
                out=self.student.post(f"/api/growth/{lid}",json=body)
                self.assertTrue(out.json()["correct"])
                self.assertEqual(self.student.post(f"/api/growth/{lid}",json=body).status_code,409)
                self.assertNotIn("q",tasks()[0])
                paper=dict(rows=[dict(uid=3,step=step,correct=False)])
                self.assertEqual(self.student.post(url+"/paper",json=paper).status_code,403)
                self.assertTrue(self.teacher.post(url+"/paper",json=paper).json()["ok"])
                self.assertEqual(self.teacher.post(url+"/paper",json=paper).status_code,409)
                self.assertEqual(self.student.post(f"/api/growth/{lid}",json={**body,"step":step+1}).status_code,409)
        self.assertEqual(tasks()[0]["step"],3)
        self.assertEqual(self.desk()["week"]["hits"],3)
        item=self.teacher.get(url).json()["people"][1]["history"][0]
        body=dict(id=item["id"],correct=True)
        self.assertEqual(self.student.post(url+"/review",json=body).status_code,403)
        self.assertTrue(self.teacher.post(url+"/review",json=body).json()["ok"])
        self.assertEqual(self.desk()["week"]["hits"],4)
        self.assertEqual(db.list_subs(self.tid)[0]["score"],50)

    def test_sample(self):
        sid,iid=self.submit()
        db.fix_item(iid,True,1)
        path=f"/api/studio/{self.tid}"
        sample=self.teacher.get(path+"/sample").json()["sample"]
        self.assertFalse({"correct","prediction","correct_answer","conf"} & set(sample))
        payload=dict(id=iid,correct=False)
        self.assertTrue(self.teacher.post(path+"/sample",json=payload).json()["match"])
        self.assertEqual(self.teacher.post(path+"/sample",json=payload).status_code,409)
        self.assertEqual(self.teacher.post(path+"/trial",json=dict(manual=6,assisted=3,cost=.5)).status_code,200)
        quality=self.desk()["quality"]
        self.assertEqual((quality["evaluated"],quality["agreement"],quality["changed"]),(1,100,1))
        self.assertEqual(db.sub_detail(sid)["score"],100)

    def test_queue(self):
        payload=dict(task_id=self.tid,student_id=2,text="2+2=4")
        self.assertEqual(self.student.post("/api/submit",data=payload).status_code,403)
        with patch.object(self.app,"_kick"):
            for i in range(50):
                data=dict(payload,student_id=2+i%2)
                self.assertTrue(self.teacher.post("/api/submit",data=data).json()["ok"])
        with closing(db.conn()) as c,c:
            c.execute("UPDATE grade_jobs SET state='running' WHERE sid=1")
        db.init()
        self.assertEqual(len(self.desk()["queue"]),50)
        calls=[]
        def stub(*args):
            calls.append(1)
            if len(calls)==1:
                raise grader.GraderError("retry")
            time.sleep(.01)
            return dict(items=[dict(no="1",answer="4",correct_answer="4",correct=True,confidence=.95)],summary=""),{}
        with patch.object(grader,"grade_primary",side_effect=stub):
            self.app._kick()
            deadline=time.monotonic()+30
            while self.app._workers and time.monotonic()<deadline:
                self.assertLessEqual(self.app._workers,2)
                time.sleep(.025)
            self.assertEqual(self.app._workers,0)
        self.assertEqual(len(calls),51)
        self.assertEqual(len(self.desk()["queue"]),0)
        self.assertEqual(self.desk()["quality"]["single"],50)
        self.assertEqual(len(self.desk()["people"]),2)

    def test_anonymous_tools(self):
        from server import agent
        self.submit()
        aliases=agent._Aliases("teacher",1)
        hidden=aliases.tool("teacher",1,"老师","student_list",{})
        student=hidden["rows"][0]
        self.assertNotIn("同名学生",str(hidden))
        self.assertNotIn("no",student)
        self.assertEqual(aliases.mask("学号01"),student["name"])
        detail=aliases.tool("teacher",1,"老师","student_detail",dict(name=student["name"]))
        self.assertEqual(detail["score"],50)
        self.assertNotIn("同名学生",str(detail))
        chunks=({"content":c} for c in student["name"]+"答对")
        self.assertEqual("".join(x["content"] for x in aliases.stream(chunks)),"同名学生答对")

    def test_photo_queue(self):
        uid=self.users[1]["id"]
        data=dict(task_id=self.tid,student_id=uid)
        with patch.object(self.app,"_kick"):
            res=self.teacher.post("/api/submit",data=data,files={"photo":("x.jpg",b"invalid")})
            self.assertFalse(res.json()["ok"])
            res=self.teacher.post("/api/submit",data=data,files={"photo":("x.jpg",b"\xff\xd8\xffstub")})
            sub=res.json()["sub"]
            self.assertEqual(sub["uid"],uid)
            self.assertEqual(self.student.get("/uploads/"+sub["photo"]).status_code,403)

    def test_legacy_password(self):
        with closing(db.conn()) as c,c:
            c.execute("UPDATE users SET pwd=? WHERE id=2",(hashlib.sha256(b"hw-salt:test001").hexdigest(),))
        self.assertIsNotNone(db.login("01","test001","student"))
        self.assertIsNone(db.login("01","bad","student"))
        self.assertTrue(db.login("01","test001","student")["pwd"].startswith("pbkdf2$"))
        self.assertTrue(db.reset_pwd("01","different"))
        self.assertEqual(self.student.get("/api/state").status_code,401)
        self.assertFalse(db.reset_pwd("teacher","different"))


if __name__=="__main__":
    unittest.main()
