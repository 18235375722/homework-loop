"""Generate offline, editable PowerPoint files from the same page list as classroom projection."""
from io import BytesIO
import re
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import HTTPException


# Worked steps for the small, built-in offline demonstration bank.
WORKED={
    '解 2x＋3＝11，求 x。':'两边同时减 3，得到 2x＝8。再除以 2，得 x＝4。代回检验，2×4＋3＝11。',
    '解 3x－6＝9，求 x。':'两边同时加 6，得到 3x＝15。再除以 3，得 x＝5。代回检验，3×5－6＝9。',
    '解 4x＋8＝0，求 x。':'两边同时减 8，得到 4x＝−8。再除以 4，得 x＝−2。代回检验，4×(−2)＋8＝0。',
    '解 2x－5＝9，求 x。':'两边同时加 5，得到 2x＝14。再除以 2，得 x＝7。代回检验，2×7－5＝9。',
    '解 3x＋4＝19，求 x。':'两边同时减 4，得到 3x＝15。再除以 3，得 x＝5。代回检验，3×5＋4＝19。',
    '解 5x－3＝2x＋9，求 x。':'两边同时减 2x，再加 3，得到 3x＝12。除以 3，得 x＝4。代回后，等号两边都等于 17。'
}


def outline(l, warmup=0, include=False):
    pages=[]
    demo=l['title'].startswith('【模拟】')
    def add(title,body,cue,notes,style='paper'):
        # Paginate long content instead of truncating questions or reducing classroom type to a footnote.
        text=' '.join(body.split())
        while text:
            end=min(len(text),150 if style!='cover' else 55)
            if end<len(text):
                breaks=[m.end() for m in re.finditer(r'[。，、！？；.?! ]',text[:end])]
                if breaks and breaks[-1]>end*.6:
                    end=breaks[-1]
            chunk,text=text[:end],text[end:].strip()
            pages.append(dict(title=title,body=chunk,cue=cue if not text else '请接着看下一页',
                              notes=notes,style=style,demo=demo))
            if not title.endswith('（续）'):
                title+='（续）'
    def paired(title,q,answer,cue,notes,style):
        add(title,answer,cue,notes,style)
        if q and len(q)<=62 and len(answer)<=62:
            pages[-1]['question']=q
    def recall(w):
        add('课前回想，先不翻笔记',w['q'],'独立作答 90 秒，标记自己有多大把握。','请先收回答案，再翻页。课后在回练名单中登记纸笔结果，或请学生在线提交。')
        paired('这一次，怎样验证答案？',w['q'],w['a'],'和同桌交换思路，找出最容易出错的一步。',w['tip'],'answer')
        add('再试着讲给同桌听',w['tip'],'用剩下的时间，写下一句给自己的提醒。','请学生用自己的话复述方法，再对照自己的步骤。')
    if warmup:
        w=next((w for w in l['warmups'] if w['id']==warmup and not w['parent']),None)
        if not w:
            raise HTTPException(404,'没有这次回练')
        add('知芽    课前 3 分钟',l['point'],'上次学过的内容，今天还记得吗？','整班可以参与。只跟进收到回练任务的学生。','cover')
        recall(w)
        return pages
    n=len(l['people'])
    m=sum(p['original']<p['total'] for p in l['people'])
    add('知芽    课堂讲评',l['point'],'试着找出容易出错的一步，再用一道新题验证。',f'本次有 {n} 人做过这个考点，其中 {m} 人曾答错。只讨论方法，不点名。','cover')
    if include and l['opener']:
        if l['opener']['title'].startswith('【模拟】')!=demo:
            raise HTTPException(400,'不能混入另一类班级数据')
        recall(l['opener'])
    e=l['example']
    brief=e.get('brief')
    if brief:
        focus=brief['focus']
        add('本班的学习地图',f"已定稿 {brief['final']} / {brief['total']} 人",
            '条形长度表示做过该考点的同学中，至少答错一次的比例。',
            '先请全班判断哪一步最容易错。仅使用每人最新定稿，考点之间可能有同一位学生。','map')
        pages[-1]['bars']=[dict(name=x['point'],n=x['affected'],total=x['asked']) for x in focus]
        p=focus[0]
        trend=p.get("trend")
        if trend and trend["n"]>=3:
            add("同一批同学，两次练习",f"上次 {trend['before']} 人出错，这次 {trend['now']} 人出错",
                f"两次都做过这个考点的有 {trend['n']} 人。题目不同，请关注解题方法。",
                f"同一批人中，{trend['improved']} 人从出错变为全对，{trend['slipped']} 人从全对变为出错。"
                "请学生回想上一次的关键步骤。不要将题目难度差异归因为遗忘。")
        add('今天要解决的问题',f"怎样做对「{p['point']}」，还能自己检查？",
            '先独立再现，再找错因，最后换一道新题验证。',
            f"用 2 分钟引入。首要考点有 {p['affected']} 人出错，{p['repeat']} 人在之前的同科作业也错过。"
            "建议主例题 8 分钟，其他易错点各 4 分钟，分层练习 6 分钟，核对与小结 5 分钟。")
    if e.get('stem'):
        source='同考点新例题' if e.get('generated') else '先独立做一遍'
        add(source,e['stem'],'把决定解法的条件圈出来，暂时不要对答案。','留出 1 分钟。请两名同学说说各自先看到了哪个条件。')
        if e.get('wrong'):
            paired('这个答案能成立吗？',e['stem'],e['wrong'],'这是曾经出现的作答。请用题目条件检验它。','只展示匿名作答。先听理由，再揭晓答案。','contrast')
        if e.get('answer'):
            paired('对照答案，定位分歧',e['stem'],e['answer'],'你的推理从哪一步开始和它不同？','请把正确答案带回题目验证。'+l['guide'],'answer')
    if demo and e.get('stem') in WORKED and WORKED[e['stem']]!=l['guide']:
        add('怎样把未知数单独留下？',WORKED[e['stem']],'为什么等号两边需要做相同的运算？','先让学生解释逆运算，再展示代入检验。')
    add('关键一步怎么做？',l['guide'],'合上笔记，用自己的话重新解释这一步。','边说边板书。再请学生说明换一个条件时，应当如何调整方法。')
    if brief:
        for i,x in enumerate(e.get('more',[]),2):
            add(f"第 {i} 个易错点 · "+x['point'][:14],x['stem'],
                '同考点新例题，先独立作答。' if x.get('generated') else '先说出决定解法的条件，再写答案。',
                f"有 {x['affected']} 人在这一考点答错。主要错因是{x['cause']}。给出 60 秒思考时间。")
            if x.get('wrong'):
                paired('找出这个作答的问题',x['stem'],x['wrong'],'这个作答满足题目中的每个条件吗？','先请学生反驳，再让同伴补全解法。','contrast')
            paired('核对结果',x['stem'],x['answer'],'对照条件标出需要修改的一步。',x['guide'],'answer')
            add('换一个条件还能做对吗？',x['guide'],'请同桌更改一个条件，解释方法是否仍然适用。','只改变一个条件，观察学生能否解释关键步骤。')
    for i,name in enumerate(('基础','巩固','挑战')):
        add(name+'练习',l['cards'][i]['q'],'独立完成分到的题，写下关键步骤和把握程度。','分层名单仅在教师端查看。完成后请先收卷，三题答案在后面。')
    add('请先交卷','你最有把握的是哪一步？哪一步还需要检查？','在纸上写下你的判断，交卷后再看参考答案。','收齐三组答卷再翻页。老师可在知芽中登记正误和把握程度。','cover')
    for i,name in enumerate(('基础','巩固','挑战')):
        paired(name+'题参考答案',l['cards'][i]['q'],l['cards'][i]['a'],'对照你的步骤，标出第一次出现差异的地方。',l['cards'][i]['q']+'   '+l['guide'],'answer')
    add('离开教室前','下次遇到同类题，你会先检查什么？','写下一句提醒。下次复习时，先凭记忆解题，再看笔记。','提示学生查看成长计划。纸笔复测可以按到期名单打印。')
    if brief:
        add('课后再验证两次','独立作答 → 标出把握 → 对照订正','下次练习时间按本次作答调整，可在线完成或由老师登记。',
            '在知芽确认开课，收齐当堂练习。答错次日再练，猜对隔两天再验，稳妥答对按三天、四天间隔跟进。复测题和名单仅教师可见。')
    return pages


# Minimal OPC package with a shared master, a blank layout, and native speaker notes.
D='http://schemas.openxmlformats.org/drawingml/2006/main'
P='http://schemas.openxmlformats.org/presentationml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS=f'xmlns:a="{D}" xmlns:p="{P}" xmlns:r="{R}"'
HEAD='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
FONT='Microsoft YaHei'
MAP='bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '+' '.join(f'{k}="{k}"' for k in ('accent1','accent2','accent3','accent4','accent5','accent6','hlink','folHlink'))
GROUP='<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'


def xmltext(value):
    return escape(re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\ud800-\udfff\ufffe\uffff]','',value))


def theme():
    colors=dict(dk1='113D34',lt1='FFFFFF',dk2='184B41',lt2='F4F8F3',accent1='087257',accent2='DD773B',
                accent3='C1E898',accent4='E7B951',accent5='21667C',accent6='7A75AA',hlink='167255',folHlink='635290')
    palette=''.join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k,v in colors.items())
    fonts=''.join(f'<a:{k}Font><a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/><a:cs typeface="{FONT}"/></a:{k}Font>' for k in ('major','minor'))
    fill='<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line=f'<a:ln w="12700">{fill}<a:prstDash val="solid"/></a:ln>'
    fx='<a:effectStyle><a:effectLst/></a:effectStyle>'
    return (f'<a:theme xmlns:a="{D}" name="知芽"><a:themeElements><a:clrScheme name="知芽">{palette}</a:clrScheme>'
            f'<a:fontScheme name="知芽">{fonts}</a:fontScheme><a:fmtScheme name="知芽"><a:fillStyleLst>{fill*3}</a:fillStyleLst>'
            f'<a:lnStyleLst>{line*3}</a:lnStyleLst><a:effectStyleLst>{fx*3}</a:effectStyleLst>'
            f'<a:bgFillStyleLst>{fill*3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def box(i,text,y,h,size,color,bold=False,note=False,area=None):
    x,w=area or ((42,456) if note else (66,828))
    ph='<p:ph type="body" idx="1"/>' if note else ''
    return f"""<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Text {i}"/><p:cNvSpPr txBox="1"/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="{x*12700}" y="{y*12700}"/><a:ext cx="{w*12700}" cy="{h*12700}"/></a:xfrm>
    <a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>
    <p:txBody><a:bodyPr wrap="square" anchor="ctr" lIns="0" rIns="0" tIns="0" bIns="0"><a:normAutofit/></a:bodyPr><a:lstStyle/>
    <a:p><a:pPr algn="l"><a:buNone/></a:pPr><a:r><a:rPr lang="zh-CN" sz="{size*100}" b="{int(bold)}">
    <a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/></a:rPr>
    <a:t>{xmltext(text)}</a:t></a:r></a:p></p:txBody></p:sp>"""


def strip(i,x,y,w,h,color):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Bar {i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x*12700}" y="{y*12700}"/><a:ext cx="{w*12700}" cy="{h*12700}"/></a:xfrm>'
            f'<a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            '<a:ln><a:noFill/></a:ln></p:spPr></p:sp>')


def page_xml(page,num,total):
    style=page['style']
    cover=style=='cover'
    bg={'cover':'0B4439','contrast':'FFF6E9','answer':'E6F5E9'}.get(style,'FAFBF7')
    ink='FFFFFF' if cover else '103F36'
    accent='C5F1A3' if cover else 'A44822' if style=='contrast' else '126850'
    body=page['body']
    size=next(v for n,v in ((14,52),(30,43),(54,35),(80,29),(116,26),(150,23)) if len(body)<=n)
    label=('知芽    模拟课堂' if page['demo'] else '知芽')+f'      {num:02} / {total:02}'
    pair=page.get('question')
    if page.get('bars'):
        content=box(3,body,105,40,19,accent,True)
        for j,b in enumerate(page['bars']):
            y,i=164+j*72,10+j*4
            fraction=b['n']/b['total']
            content+=box(i,b['name'],y,55,19,ink,True,area=(66,244))
            content+=strip(i+1,322,y+18,362,19,'DFEEE6')
            content+=strip(i+2,322,y+18,max(2,round(362*fraction)),19,'168363' if j else 'D27C30')
            content+=box(i+3,f"{b['n']} / {b['total']} 人  ·  {fraction:.0%}",y,55,18,ink,True,area=(709,205))
    elif pair:
        content=box(6,pair,117,108,24 if len(pair)>28 else 31,ink)
        content+=box(3,body,232,136,min(size,26 if len(body)>32 else 41),accent,True)
    else:
        content=box(3,body,117,253,size,accent if style=='contrast' else ink,size>=35)
    blocks=(strip(7,66,23,56,6,accent)+strip(8,66,464,828,1,'488475' if cover else 'CDDFD7')
            +strip(9,66,464,max(1,round(828*num/total)),3,accent)
            +box(2,page['title'],45,62,21 if cover else 32,accent if cover else ink,True)
            +content
            +box(4,page['cue'],386,76,21,accent)+box(5,label,478,30,14,accent))
    return (f'<p:sld {NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg}"/></a:solidFill>'
            f'<a:effectLst/></p:bgPr></p:bg><p:spTree>{GROUP}{blocks}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def pptx(pages):
    out=BytesIO()
    types=[]
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        def put(path,content,kind=''):
            z.writestr(path,HEAD+content)
            if kind:
                mime='application/vnd.openxmlformats-officedocument.'+kind+'+xml'
                types.append(f'<Override PartName="/{path}" ContentType="{mime}"/>')
        def rel(path,links):
            entries=''.join(f'<Relationship Id="rId{i}" Type="{R}/{kind}" Target="{target}"/>' for i,(kind,target) in enumerate(links,1))
            put(path,'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+entries+'</Relationships>')
        rel('_rels/.rels',[('officeDocument','ppt/presentation.xml')])
        put('ppt/theme/theme1.xml',theme(),'theme')
        prefix='presentationml.'
        blank=f'<p:cSld><p:spTree>{GROUP}</p:spTree></p:cSld>'
        put('ppt/slideMasters/slideMaster1.xml',f'<p:sldMaster {NS}>{blank}<p:clrMap {MAP}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',prefix+'slideMaster')
        rel('ppt/slideMasters/_rels/slideMaster1.xml.rels',[('slideLayout','../slideLayouts/slideLayout1.xml'),('theme','../theme/theme1.xml')])
        put('ppt/slideLayouts/slideLayout1.xml',f'<p:sldLayout {NS} type="blank" preserve="1">{blank}</p:sldLayout>',prefix+'slideLayout')
        rel('ppt/slideLayouts/_rels/slideLayout1.xml.rels',[('slideMaster','../slideMasters/slideMaster1.xml')])
        put('ppt/notesMasters/notesMaster1.xml',f'<p:notesMaster {NS}>{blank}<p:clrMap {MAP}/></p:notesMaster>',prefix+'notesMaster')
        rel('ppt/notesMasters/_rels/notesMaster1.xml.rels',[('theme','../theme/theme1.xml')])
        links=[('slideMaster','slideMasters/slideMaster1.xml'),('notesMaster','notesMasters/notesMaster1.xml')]
        ids=[]
        for n,page in enumerate(pages,1):
            links.append(('slide',f'slides/slide{n}.xml'))
            ids.append(f'<p:sldId id="{255+n}" r:id="rId{n+2}"/>')
            put(f'ppt/slides/slide{n}.xml',page_xml(page,n,len(pages)),prefix+'slide')
            rel(f'ppt/slides/_rels/slide{n}.xml.rels',[('slideLayout','../slideLayouts/slideLayout1.xml'),('notesSlide',f'../notesSlides/notesSlide{n}.xml')])
            note=box(2,page['notes'],302,365,14,'103F36',note=True)
            put(f'ppt/notesSlides/notesSlide{n}.xml',f'<p:notes {NS}><p:cSld><p:spTree>{GROUP}{note}</p:spTree></p:cSld></p:notes>',prefix+'notesSlide')
            rel(f'ppt/notesSlides/_rels/notesSlide{n}.xml.rels',[('notesMaster','../notesMasters/notesMaster1.xml'),('slide',f'../slides/slide{n}.xml')])
        rel('ppt/_rels/presentation.xml.rels',links)
        put('ppt/presentation.xml',f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst><p:sldIdLst>{"".join(ids)}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',prefix+'presentation.main')
        put('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'+''.join(types)+'</Types>')
    return out.getvalue()
