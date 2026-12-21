"""端到端教学流程。仅在临时班级中推进日期，不修改系统时间。"""
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

import test_classroom
from server import db, studio, courseware, retention


class Retention(unittest.TestCase):
    client=test_classroom.Classroom.client
    submit=test_classroom.Classroom.submit

    def setUp(self):
        test_classroom.Classroom.setUp(self)
        self.submit()
        self.submit(1)
        self.day=date.today()
        self.body=dict(prepare=True,point='函数',planned=str(self.day),guide='将同名学生的结果代回原式',
                       example=dict(stem='求 3x+4=19 的解',wrong='7',answer='5'),
                       cards=[dict(q=f'课堂题{i}',a=str(i+1)) for i in range(5)])
        self.endpoint=f'/api/studio/{self.tid}/lesson'
        self.lid=self.teacher.post(self.endpoint,json=self.body).json()['id']
        self.url=f'/api/lesson/{self.lid}'
        self.practice=f'/api/growth/{self.lid}'

    def task(self):
        return self.student.get('/api/growth').json()['tasks'][0]

    def lesson(self):
        return self.teacher.get(self.url).json()

    def start(self):
        self.assertEqual(self.teacher.post(self.url+'/start').status_code,200)

    def summary(self):
        lessons=self.teacher.get(f'/api/studio/{self.tid}').json()['lessons']
        return next(l for l in lessons if l['id']==self.lid)

    def test_prepare_and_export(self):
        db.init()
        self.assertEqual(self.student.get('/api/growth').json()['tasks'],[])
        self.assertEqual(self.student.post(self.practice,json=dict(step=0,answer='2')).status_code,409)
        for path in ('/api/retention',self.url+'/slides',self.url+'/slides.pptx'):
            self.assertEqual(self.student.get(path).status_code,403)
        self.assertEqual(self.student.post(self.url+'/start').status_code,403)
        res=self.teacher.get(self.url+'/slides.pptx')
        self.assertIn('attachment',res.headers['content-disposition'])
        with ZipFile(BytesIO(res.content)) as z:
            for name in z.namelist():
                ElementTree.fromstring(z.read(name))
            text=''.join(z.read(name).decode() for name in z.namelist())
            for item in ('同名学生','课堂题3','课堂题4','答案不公开'):
                self.assertNotIn(item,text)
            self.assertIn('求 3x+4=19 的解',text)
            self.assertIn('notesSlide',text)
        self.start()
        self.assertEqual(self.teacher.post(self.url+'/start').status_code,409)
        self.assertNotIn('guide',self.task())
        self.assertNotIn('cards',self.task())
        self.assertIn('q',self.task())
        with db.conn() as c:
            c.execute("INSERT INTO classrooms VALUES(2,'测试二班')")
        c.close()
        self.assertEqual(self.teacher.post('/api/room',json={'room':2}).status_code,200)
        self.assertEqual(self.teacher.get(self.url+'/slides.pptx').status_code,404)
        self.assertFalse(self.teacher.get('/api/retention').json()['lessons'])

    def test_rescheduling_and_review(self):
        self.start()
        paper=dict(rows=[dict(uid=2,step=0,correct=False,confidence='sure')])
        self.assertEqual(self.teacher.post(self.url+'/paper',json=paper).status_code,200)
        self.assertEqual(self.task()['signal'],'自信答错')
        row=self.summary()
        self.assertEqual((row['done'],row['completed'],row['due'],row['eligible']),(1,0,0,0))
        self.assertEqual(self.task()['due'],str(self.day+timedelta(days=1)))
        pid=self.lesson()['people'][0]['history'][0]['id']
        self.teacher.post(self.url+'/review',json=dict(id=pid,correct=True))
        self.assertEqual(self.task()['due'],str(self.day+timedelta(days=3)))
        self.assertEqual(self.teacher.post(self.url+'/paper',json=paper).status_code,409)
        self.assertEqual(retention.gap(1,True,'guess',True),2)
        self.assertEqual(retention.gap(1,False,'sure',False),4)

    def test_recall_and_delayed_transfer(self):
        self.start()
        with patch.object(studio,'date',wraps=date) as clock:
            def day(i):
                clock.today.return_value=self.day+timedelta(days=i)
                return str(clock.today())
            def answer(step,value,confidence):
                res=self.student.post(self.practice,json=dict(step=step,answer=value,confidence=confidence))
                self.assertEqual(res.status_code,200,res.text)
                return res.json()
            day(0)
            self.assertEqual(answer(0,'1','guess')['due'],day(2))
            self.assertEqual(self.summary()['due'],1)
            self.assertEqual(answer(1,'4','sure')['due'],day(6))
            answer(2,'0','sure')
            self.assertEqual(self.task()['signal'],'自信答错')
            progress=self.teacher.get('/api/retention').json()['lessons'][0]
            self.assertEqual((progress['due'],progress['eligible'],progress['relapse']),(1,1,1))
            row=self.summary()
            self.assertEqual((row['n'],row['done'],row['completed'],row['due'],row['eligible']),(2,1,1,0,1))
            warm=dict(q='回练甲',a='6',tip='讲解',due=day(6),uids=[2],
                      verify=dict(q='延时题乙',a='8',tip='验证方法'))
            route=self.url+'/warmup'
            self.assertEqual(self.student.post(route,json=warm).status_code,403)
            self.assertEqual(self.teacher.post(route,json={**warm,'uids':[3]}).status_code,409)
            res=self.teacher.post(route,json=warm)
            self.assertEqual(res.json()['count'],1)
            row=self.summary()
            self.assertEqual((row['due'],row['eligible']),(1,0))
            self.assertEqual(self.teacher.post(route,json=warm).status_code,409)
            other=self.teacher.post(self.endpoint,json=self.body).json()['id']
            deck=self.teacher.get(f'/api/lesson/{other}/slides?include=true').text
            self.assertIn('回练甲',deck)
            self.assertNotIn('延时题乙',deck)
            self.assertNotIn('延时题乙',str(self.task()))
            self.assertEqual(self.task()['q'],'回练甲')
            due=answer(3,'6','sure')['due']
            self.assertNotIn('q',self.task())
            self.assertEqual(self.student.post(self.practice,json=dict(step=4,answer='8')).status_code,409)
            result=self.lesson()['warmups'][0]
            self.assertEqual((result['changed'],result['previous']),(1,1))
            self.assertEqual(self.teacher.get(self.url+'/slides?warmup=2').status_code,404)
            self.assertNotIn('回练甲',self.teacher.get(f'/api/lesson/{other}/slides?include=true').text)
            self.assertEqual(due,day(13))
            self.assertEqual(self.task()['q'],'延时题乙')
            self.assertTrue(answer(4,'8','normal')['correct'])
            self.assertFalse(self.task()['pending'])
            self.assertFalse(self.lesson()['people'][0]['eligible'])
            self.assertEqual(self.lesson()['warmups'][1]['hits'],1)
            self.assertEqual(db.list_subs(self.tid)[0]['score'],50)

    def test_long_content(self):
        l=self.lesson()
        l['guide']='测<&试'*125
        pages=courseware.outline(l)
        self.assertTrue(all(len(p['body'])<=150 for p in pages))
        with ZipFile(BytesIO(courseware.pptx(pages))) as z:
            for name in z.namelist():
                ElementTree.fromstring(z.read(name))


if __name__=='__main__':
    unittest.main()
