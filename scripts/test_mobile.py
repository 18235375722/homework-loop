"""合成测试卷，验证预览权限、方向、大小和统计结果。"""
import unittest
from io import BytesIO

from PIL import Image
import test_classroom
from server import db, previews


class Mobile(unittest.TestCase):
    setUp=test_classroom.Classroom.setUp
    client=test_classroom.Classroom.client
    submit=test_classroom.Classroom.submit
    def test_preview(self):
        self.submit(1)
        path=db.UPLOADS / '1.jpg'
        exif=Image.Exif()
        exif[274]=6
        exif[270]='test metadata'
        Image.effect_noise((1800,1200),25).convert('RGB').save(path,quality=84,exif=exif)
        original=path.read_bytes()
        owner=self.client(self.users[1]['id'])
        before=previews._resize.cache_info().hits
        for size in ('thumb','preview'):
            url='/uploads/1.jpg?size='+size
            response=self.teacher.get(url)
            self.assertEqual(response.status_code,200)
            self.assertIn('no-store',response.headers['Cache-Control'])
            self.assertLess(len(response.content),len(original))
            with Image.open(BytesIO(response.content)) as photo:
                self.assertEqual(photo.height,previews.SIZES[size])
                self.assertGreater(photo.height,photo.width)
                self.assertFalse(photo.getexif())
            self.assertEqual(self.student.get(url).status_code,403)
            self.assertEqual(owner.get(url).content,response.content)
            print(size,len(response.content),'of',len(original),'bytes')
        self.assertEqual(previews._resize.cache_info().hits-before,2)
        self.assertEqual(self.teacher.get('/uploads/1.jpg').content,original)
        self.assertEqual(original,path.read_bytes())

    def test_summary(self):
        self.submit()
        self.submit(1,pending=True)
        data=self.teacher.get('/api/class',params={'task_id':self.tid}).json()
        self.assertEqual(data['stats'],{k:v for k,v in self.teacher.get('/api/stats').json().items() if k!='ok'})
        self.assertEqual([r['wrong'] for r in data['students']],[1,0])
        self.assertEqual([r['avg'] for r in db.student_overview(self.tid)],[50,0])
        self.assertEqual(self.teacher.get('/').headers.get('content-encoding'),'gzip')


if __name__=='__main__':
    unittest.main()
