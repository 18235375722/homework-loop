"""以实际作答日为起点。复习间隔是可解释的教学安排，不估算记忆概率。"""
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
import re

from fastapi import HTTPException


def example(c, tid, point):
    """只看最近有效定稿。题号相同时优先选错答人数最多的题。"""
    rows = c.execute("""
        SELECT i.no,i.stem,i.answer,i.correct_answer,i.error_type,i.analysis,s.uid,t.paper
        FROM v_tasks t JOIN v_subs s ON t.id=s.task_id JOIN items i ON i.sub_id=s.id
        WHERE t.id=? AND s.status='ok' AND s.verify!='pending' AND i.correct=0
        AND COALESCE(NULLIF(i.point,''),'综合')=?
        AND s.id=(SELECT MAX(id) FROM subs WHERE task_id=t.id AND uid=s.uid AND status IN ('ok','check'))
        ORDER BY i.seq,i.id""", (tid,point)).fetchall()
    if not rows:
        return {}
    number=Counter(r['no'] for r in rows).most_common(1)[0][0]
    group=[r for r in rows if r['no']==number]
    row=group[0]
    stem=row['stem']
    if row['paper'] and number.isdigit() and len(number)<4:
        try:
            paper=json.loads(row['paper'])
            if isinstance(paper,list) and 0<int(number)<=len(paper):
                stem=paper[int(number)-1]
        except ValueError:
            pass
    wrong=Counter(r['answer'] for r in group if r['answer'] and r['answer']!='未作答').most_common(1)
    # 单人的自由作答不自动进入课件，避免把个人信息当成共性错误。
    common=wrong[0][0] if wrong and wrong[0][1]>=2 else ''
    same=[r for r in group if r['answer']==common] or group
    mode=lambda field: Counter(r[field] for r in same if r[field]).most_common(1)
    return dict(number=number, count=len({r['uid'] for r in group}),
                stem=stem or '', wrong=common, answer=(mode('correct_answer') or [('',0)])[0][0],
                cause=(mode('error_type') or [('未分类',0)])[0][0])


def sanitized(c, value):
    names=[x[0] for x in c.execute("SELECT name FROM v_users WHERE role='student' AND length(name)>=2")]
    def redact(text):
        if isinstance(text,dict):
            return {k:redact(v) for k,v in text.items()}
        if isinstance(text,list):
            return [redact(v) for v in text]
        if not isinstance(text,str):
            return text
        for name in names:
            if name in text:
                text=text.replace(name,'某同学')
        return re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)|(?:姓名|学号)\s*[：:]?\s*\w+', '（已隐去）',text)
    return redact(value)


def gap(step, ok, confidence, adaptive):
    if not adaptive:
        return (3,4,0)[step]
    if not ok:
        return 1
    if confidence=='guess':
        return 2
    return 3 if step==0 else 4


def flag(history):
    if not history:
        return '待作答'
    last=history[-1]
    if not last['correct']:
        if last.get('confidence')=='sure':
            return '自信答错'
        if len(history)>1 and history[-2]['correct']:
            return '由对转错'
        return '连续答错' if len(history)>1 else '首轮答错'
    if last.get('confidence')=='guess':
        return '猜对待验'
    if len(history)>1 and not history[-2]['correct']:
        return '刚刚改对'
    if len(history)>=3:
        return '连续答对'
    return '等待复测'


def at_risk(hist):
    return bool(hist and (not hist[-1]['correct'] or hist[-1].get('confidence')=='guess'))


def enrich(c, lesson):
    lid=lesson['id']
    plan=c.execute("SELECT * FROM lesson_plans WHERE lesson=?",(lid,)).fetchone()
    task=c.execute("SELECT subject FROM v_tasks WHERE id=?",(lesson['task_id'],)).fetchone()
    lesson.update(subject=task[0],planned=plan['planned'] if plan else lesson['published'][:10],
                  taught=plan['taught'] if plan else lesson['published'],adaptive=bool(plan))
    lesson['example']=json.loads(plan['example']) if plan else sanitized(c,example(c,lesson['task_id'],lesson['point']))
    lesson['warmups']=[dict(r) for r in c.execute("SELECT * FROM warmups WHERE lesson=? ORDER BY id",(lid,))]
    for w in lesson['warmups']:
        w.update(n=0,done=0,hits=0,changed=0,previous=0)
    by_id={w['id']:w for w in lesson['warmups']}
    invites={(r['uid'],r['step']):r['warmup'] for r in c.execute("SELECT * FROM invitations WHERE lesson=?",(lid,))}
    for p in lesson['people']:
        hist=p['history']
        p['signal']=flag(hist)
        p['relapse']=bool(len(hist)>1 and hist[-2]['correct'] and not hist[-1]['correct'])
        p['warmup']=invites.get((p['uid'],p['step']))
        p['eligible']=p['step']>=3 and not p['warmup'] and at_risk(hist)
        if p['warmup']:
            by_id[p['warmup']]['n']+=1
            p['delayed']=bool(by_id[p['warmup']]['parent'])
            w=by_id[p['warmup']]
            if p['due']<=lesson['today']:
                w['ready']=w.get('ready',0)+1
        for h in hist[3:]:
            step=h['step']
            w=by_id[invites[p['uid'],step]]
            h['warmup']=w['id']
            h['delayed']=bool(w['parent'])
            w['n']+=1
            w['done']+=1
            w['hits']+=h['correct']
            if not hist[step-1]['correct']:
                w['previous']+=1
                w['changed']+=h['correct']
    lesson['opener']=opener(c,lesson['subject'],lesson['today'],lid,lesson['title'].startswith('【模拟】'))
    return lesson


def opener(c,subject,today,lid,demo):
    row=c.execute("""SELECT w.id,w.q,w.a,w.tip,l.point,l.title FROM warmups w
        JOIN v_lessons l ON w.lesson=l.id JOIN v_tasks t ON t.id=l.task_id
        JOIN invitations i ON i.warmup=w.id JOIN targets x ON x.lesson=i.lesson AND x.uid=i.uid AND x.step=i.step
        WHERE t.subject=? AND w.parent IS NULL AND w.due<=? AND l.id!=? AND (l.title LIKE '【模拟】%')=? GROUP BY w.id
        ORDER BY w.due,count(*) DESC,w.id LIMIT 1""",(subject,today,lid,demo)).fetchone()
    return dict(row) if row else None


def board(c,today):
    """按教师当前班级和学科批量读取进度，避免每名学生重复查库。"""
    lessons={r['id']:dict(r,people=[],due=0,risk=0,eligible=0,done=0,relapse=0,started=0,open_count=0)
             for r in c.execute("""SELECT l.id,l.point,l.title,l.task_id,t.subject,
             COALESCE(p.planned,substr(l.published,1,10)) planned, COALESCE(p.taught,l.published) taught
             FROM v_lessons l JOIN v_tasks t ON l.task_id=t.id LEFT JOIN lesson_plans p ON p.lesson=l.id
             ORDER BY planned DESC,l.id DESC""")}
    history=defaultdict(list)
    for r in c.execute("""SELECT p.lesson,p.uid,p.correct,s.confidence,p.at,w.parent IS NOT NULL AS delayed FROM practices p
            JOIN v_lessons l ON l.id=p.lesson LEFT JOIN practice_signals s ON s.practice=p.id
            LEFT JOIN invitations i ON i.lesson=p.lesson AND i.uid=p.uid AND i.step=p.step
            LEFT JOIN warmups w ON w.id=i.warmup ORDER BY p.step"""):
        history[r['lesson'],r['uid']].append(dict(correct=r['correct'],confidence=r['confidence'],at=r['at'][:10],delayed=r['delayed']))
    for r in c.execute("""SELECT t.*,u.name,u.username AS no,i.warmup FROM targets t
            JOIN v_lessons l ON l.id=t.lesson JOIN v_users u ON u.id=t.uid
            LEFT JOIN invitations i ON i.lesson=t.lesson AND i.uid=t.uid AND i.step=t.step ORDER BY u.username"""):
        entry=lessons[r['lesson']]
        hist=history[r['lesson'],r['uid']]
        pending=bool(entry['taught'] and (r['step']<3 or r['warmup']))
        due=pending and r['due']<=today
        risk=at_risk(hist)
        eligible=risk and not pending
        relapse=bool(len(hist)>1 and hist[-2]['correct'] and not hist[-1]['correct'])
        entry['people'].append(dict(uid=r['uid'],name=r['name'],no=r['no'],history=hist,signal=flag(hist),
                                    original=r['original'],total=r['total'],due=r['due'] if pending else '',
                                    eligible=eligible,relapse=relapse))
        for k,v in dict(due=due,risk=risk,eligible=eligible,done=len(hist)>=3,started=bool(hist),
                        relapse=relapse,open_count=pending).items():
            entry[k]+=int(v)
    return dict(today=today,lessons=list(lessons.values()))


def after_recall(c,lid,uid,step,ok,confidence,day):
    """回练后每人独立排期。教师更改最新一次判定时只更新未交的验证题。"""
    row=c.execute("""SELECT w.id FROM invitations i JOIN warmups w ON w.parent=i.warmup
        WHERE i.lesson=? AND i.uid=? AND i.step=?""",(lid,uid,step)).fetchone()
    if not row:
        return ''
    days=1 if not ok else 2 if confidence=='guess' else 7
    due=(day+timedelta(days=days)).isoformat()
    c.execute("INSERT OR IGNORE INTO invitations VALUES(?,?,?,?)",(lid,uid,step+1,row['id']))
    c.execute("UPDATE targets SET due=? WHERE lesson=? AND uid=? AND step=?",(due,lid,uid,step+1))
    return due


def schedule(c,l,card,verify,when,now):
    try:
        day=date.fromisoformat(when)
    except (ValueError,TypeError):
        raise HTTPException(400,'请选择回练日期')
    if day<date.fromisoformat(l['today']):
        raise HTTPException(400,'回练日期不能早于今天')
    used={x['q'] for x in l['cards']+l['warmups']} | {l['example'].get('stem')}
    if card['q'] in used or verify['q'] in used or card['q']==verify['q']:
        raise HTTPException(400,'请换一道不同的回练题')
    people=[p for p in l['people'] if p['eligible']]
    if not people:
        raise HTTPException(409,'当前没有待安排的学生，请刷新')
    wid=c.execute("INSERT INTO warmups(lesson,q,a,tip,due,created) VALUES(?,?,?,?,?,?)",
                  (l['id'],card['q'],card['a'],card['tip'],day.isoformat(),now)).lastrowid
    c.execute("INSERT INTO warmups(lesson,q,a,tip,due,created,parent) VALUES(?,?,?,?,?,?,?)",
              (l['id'],verify['q'],verify['a'],verify['tip'],'',now,wid))
    for p in people:
        c.execute("INSERT INTO invitations VALUES(?,?,?,?)",(l['id'],p['uid'],p['step'],wid))
        c.execute("UPDATE targets SET due=? WHERE lesson=? AND uid=?",(day.isoformat(),l['id'],p['uid']))
    return dict(id=wid,count=len(people))
