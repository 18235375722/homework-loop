"""仅用于明确授权的新班级演示。以事务写入，已存在的班级拒绝覆盖。"""
import json
import random
import re
import secrets
import sys
from contextlib import closing
from datetime import date, timedelta

from server import db, studio
from server.equivalence import guard
from .room_bank import COURSES, NAMES


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def cards(rows, tip):
    return [dict(q=q,a=a,tip=tip) for q,a,_ in rows]


def exam(c, subject, entries, roster, previous, rng):
    day = date.today()-timedelta(days=8 if previous else 0)
    slot = 0 if previous else 3
    topics = entries if not previous else entries[::-1]
    focus = topics[0][0]
    title = "【模拟】"+subject+" · "+focus+(" 诊断测验" if previous else " 随堂小测")
    paper, bank, material, variants = [], [], {}, {}
    for point, tip, cause, content in topics:
        rows = [line.split("|") for line in content.splitlines()]
        assert len(rows)==11 and all(len(r)==3 for r in rows)
        if point==focus:
            practice=rows[6:]
        variant=rows[3-slot:6-slot]
        variants[point]=dump(cards(variant,tip))
        material[point]=dict(tip=tip,variants=[q for q,_,_ in variant])
        for q,a,wrong in rows[slot:slot+3]:
            paper.append(q)
            bank.append((point,tip,cause,q,a,wrong))
    code=secrets.token_hex(3).upper()
    while c.execute("SELECT 1 FROM tasks WHERE code=?",(code,)).fetchone():
        code=secrets.token_hex(3).upper()
    tid=c.execute("INSERT INTO tasks(code,title,subject,created,class_id,paper,answer_text,handout_html,handout_n) "
                  "VALUES(?,?,?,?,2,?,?,?,40)", (code,title,subject,str(day)+" 08:00",dump(paper),
                  dump([a for _,_,_,_,a,_ in bank]),dump(dict(examples=material)))).lastrowid
    guide=topics[0][1]
    lid=c.execute("INSERT INTO lessons(task_id,point,title,guide,cards,published) VALUES(?,?,?,?,?,?)",
                  (tid,focus,title,guide,dump(cards(practice,guide)),str(day)+" 10:00")).lastrowid
    order=list(roster)
    rng.shuffle(order)
    low,mid,affected=rng.randint(1,4),rng.randint(7,12),rng.randint(19,30)
    secondary=set(rng.sample(range(40),rng.randint(8,16)))
    for idx,(uid,no,name) in enumerate(order):
        missed=rng.sample(range(3),3 if idx<low else 2 if idx<mid else 1 if idx<affected else 0)
        if idx in secondary:
            missed.append(rng.randrange(3,6))
        items=[]
        for j,(point,tip,cause,q,a,wrong) in enumerate(bank):
            response=wrong if j in missed else a
            correct=response==a
            items.append(dict(no=str(j+1),point=point,answer=response,correct_answer=a,
                              correct=correct,confidence=1.0,error_type="" if correct else cause,
                              analysis=q+"\n"+tip,reason="模拟测验 · 按标准答案核对"))
        guard(items,subject)
        assert not any(i.get("need_review") for i in items)
        score=round(100*sum(i["correct"] for i in items)/len(items))
        at=f"{day} 09:{rng.randrange(45):02d}"
        comment="本次全部答对。试着用自己的话讲解一道题。" if not missed else "先订正第"+"、".join(str(j+1) for j in sorted(missed))+"题。"+bank[missed[0]][1]
        sid=c.execute("INSERT INTO subs(task_id,uid,no,name,status,score,summary,note,at,verify) "
                      "VALUES(?,?,?,?,'ok',?,?,?,?,'demo')",
                      (tid,uid,no,name,score,comment,"模拟文字答卷",at)).lastrowid
        db._record_items(c,sid,items,"模拟核对")
        c.execute("UPDATE grade_events SET at=? WHERE sid=?", (at,sid))
        for pt,cached in variants.items():
            c.execute("UPDATE items SET similar=? WHERE sub_id=? AND point=? AND correct=0",(cached,sid,pt))
        n=sum(i["correct"] for i in items[:3])
        level=2 if n==3 else 1 if n==2 else 0
        c.execute("INSERT INTO targets(lesson,uid,original,total,level,due) VALUES(?,?,?,3,?,?)",
                  (lid,uid,n,level,day.isoformat()))
        if previous:
            for step,offset in enumerate((0,3,7)):
                _,a,b=practice[level if not step else step+2]
                error=rng.random()<((.45,.32,.18)[step] if n<3 else .08)
                stamp=f"{day+timedelta(days=offset)} 10:{rng.randrange(20,55):02d}"
                studio.mark(c,lid,uid,step,b if error else a,None,simulated_at=stamp)
    return tid


def seed(hashes):
    if len(hashes)!=45 or not all(re.fullmatch(r"pbkdf2\$[0-9a-f]{32}\$[0-9a-f]{64}",x) for x in hashes):
        raise ValueError("需要 45 份独立密码摘要")
    token=db.scope.set((2,""))
    try:
        with closing(db.conn()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM classrooms WHERE id=2").fetchone():
                raise RuntimeError("二班已存在，拒绝重复导入")
            c.execute("INSERT INTO classrooms VALUES(2,'知芽二班')")
            used={r[0].casefold() for r in c.execute("SELECT username FROM users")}
            numbers={int(n) for n in used if n.isdecimal() and len(n)<16}
            accounts,students=[],[]
            def add(role,no,name,subject=""):
                uid=c.execute("INSERT INTO users(role,username,name,pwd,created,class_id,teaches) VALUES(?,?,?,?,?,2,?)",
                              (role,no,name,hashes[len(accounts)],db.now(),subject)).lastrowid
                used.add(no.casefold())
                accounts.append([role,subject,no,name])
                return uid
            for subject,name,base,_ in COURSES:
                no=base
                while no.casefold() in used:
                    no=base+"_"+secrets.token_hex(2)
                add("teacher",no,name,subject)
            number=260201
            for name in NAMES:
                while number in numbers or str(number) in used:
                    number+=1
                uid=add("student",str(number),name)
                students.append((uid,str(number),name))
                number+=1
            assert len(students)==40 and len(accounts)==45
            rng=random.Random(260218)
            tasks=[]
            for previous in (True,False):
                for subject,_,_,content in COURSES:
                    tasks.append(exam(c,subject,content,students,previous,rng))
            counts={k:c.execute("SELECT count(*) FROM v_"+k).fetchone()[0] for k in ("users","tasks","subs","items","lessons")}
            assert counts==dict(users=45,tasks=10,subs=400,items=2400,lessons=10), counts
            attempts=c.execute("SELECT count(*) FROM practices WHERE lesson IN(SELECT id FROM v_lessons)").fetchone()[0]
            assert attempts==600
            return dict(accounts=accounts,counts=counts,attempts=attempts,tasks=tasks)
    finally:
        db.scope.reset(token)


if __name__=="__main__":
    if sys.argv[1:]!=["--create-class-2"]:
        raise SystemExit("需要明确指定 --create-class-2")
    print(dump(seed(json.load(sys.stdin))))
