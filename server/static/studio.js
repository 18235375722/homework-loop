/* 讲评工作台。使用主页面的登录态与 API，不缓存学生信息到浏览器。 */

const levels=['基础','巩固','挑战','第一次复测','第二次复测'];
const stages=['当堂练习','第一次复测','第二次复测'];
const postJSON=(path,data)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const rate=n=>n==null?'—':n+'%';
const value=n=>n==null?'—':n;
const studioPath=()=>'/api/studio/'+(S.tid||0);
function scoreText(s){
  const b=s.bounds;
  return s.status==='check' ? (b?.pending?b.low+'–'+b.high:'待核定') : s.score;
}
// 侧栏和移动端共用入口及权限判断。
const teachingLinks=[
  ['studio','工作台','home'],['all','作业提交','tray'],['todo','待处理','verify'],
  ['lessons','备课与授课','screen'],['recall','复测跟进','seed']
];
const classLinks=[['class','我的班级','group'],['students','学生名单','person'],['quality','批改质量','audit'],['week','教学周报','bars']];
const pendingSubs=()=>S.state.subs.filter(s=>['check','error','blur'].includes(s.status));
function navEntry([key,name,glyph],mobile=false){
  const n=key==='todo'||(mobile&&key==='all')?pendingSubs().length:0;
  const selected=S.tab===key||mobile&&(key==='more'?classLinks.some(([k])=>k===S.tab):key==='all'&&S.tab==='todo');
  return `<button class="navItem" ${selected?'aria-current="page"':''} onclick="${key==='more'?'teacherMenu()':`goDesk('${key}')`}">
    ${icon(glyph)}<span>${name}</span>${n?`<b>${n}</b>`:''}</button>`;
}
function goDesk(tab){
  if($('modal').dataset.kind==='teacherMenu')closeModal();
  setTab(tab);window.scrollTo(0,0);
}
function deskTools(){
  const admin=S.state.view?.admin;
  return `<button class="navItem" onclick="closeModal();openLottery()"><span class="rollIcon">${icon('draw')}</span>随机点名</button>
    ${admin?`<button class="navItem" onclick="closeModal();manageTeachers()">${icon('staff')}学科教师</button>
    <button class="navItem" onclick="closeModal();openAccountModal()">${icon('person')}学生账号</button>`:''}
    ${S.state.models?.length?`<button class="navItem" onclick="gradeOptions()">${icon('sliders')}批改设置</button>`:''}`;
}
function teacherMenu(){
  panel('更多功能',`<div class="moreLinks">${classLinks.map(x=>navEntry(x)).join('')}${deskTools()}</div>`,'teacherMenu');
}
function teacherProfile(){
  panel('教师账号',`<p>${esc(S.name)}　${esc(S.state.username)}</p>
    <div class="row"><button class="btn" onclick="closeModal();openPwdModal()">修改密码</button>
    <button class="btn" onclick="logout()">退出登录</button></div>`,'profile');
}
function gradeOptions(){
  const st=S.state;
  panel('批改设置',`<label class="f"><span>批改方式</span><select id="gradeChoice">
    ${st.models.map(m=>`<option value="${esc(m.id)}" ${m.id===st.grade_model?'selected':''}>${esc(m.label)}</option>`).join('')}
    </select></label><p class="muted">切换后只对新提交的作业生效。</p>
    <button class="btn red" onclick="setGradeModel($('gradeChoice').value);closeModal()">保存设置</button>`,'settings');
}
function teacherNav(){
  const dock=[teachingLinks[0],['all','作业','tray'],['lessons','备课授课','screen'],['recall','复测','seed'],['more','更多','more']];
  return `<aside class="sideRail"><nav aria-label="教师工作区">
    ${teachingLinks.map(x=>navEntry(x)).join('')}
    <hr>${classLinks.map(x=>navEntry(x)).join('')}
    <hr>${deskTools()}</nav></aside>
    <nav class="mobileDock" aria-label="移动工作区">${dock.map(x=>navEntry(x,true)).join('')}</nav>`;
}
function roomBar(){
  const v=S.state.view;
  return `<header class="teacherBar"><button class="logo" aria-label="知芽教师工作台" onclick="goDesk('studio')">${brand}</button>
    <div class="scopeBar">
    ${v?`<label class="scopePick">${icon('group')}<select aria-label="切换班级" onchange="chooseRoom(Number(this.value))">
      ${v.classes.map(c=>`<option value="${c.id}" ${v.room===c.id?'selected':''}>${esc(c.name)}</option>`).join('')}</select>${icon('down')}</label>
      ${v.admin?`<label class="scopePick"><select aria-label="切换学科" onchange="chooseRoom(${v.room},this.value)"><option value="">全部学科</option>
      ${v.subjects.map(p=>`<option ${v.subject===p?'selected':''}>${esc(p)}</option>`).join('')}</select>${icon('down')}</label>`:`<b>${esc(v.subject)}</b>`}`:''}
      <span class="scopeSize">${S.state.students.length} 名学生</span><div class="spacer"></div>
      <span class="tutorSlot"></span>
      <button class="rollShortcut" onclick="openLottery()" aria-label="随机点名">${icon('draw')}<span>随机点名</span></button>
      <button class="profileBtn" aria-label="教师账号与退出" onclick="teacherProfile()"><i>${esc(Array.from(S.name||'师')[0])}</i><span>${esc(S.name)}</span>${icon('down')}</button>
    </div></header>`;
}
function deskHeading(){
  const {task:t,tasks}=S.state;
  const scoped=['studio','all','todo','lessons','quality','class','students'].includes(S.tab);
  const title=[...teachingLinks,...classLinks].find(([k])=>k===S.tab)?.[1];
  const rawTitle=t?.title.replace(/^【模拟】/,'').trim()||'';
  const prefix=t?.subject+' · ';
  const taskTitle=rawTitle.startsWith(prefix)?rawTitle.slice(prefix.length):rawTitle;
  const showTools=!!t&&['studio','all','todo','lessons'].includes(S.tab);
  const options=tasks.map(x=>`<option value="${x.id}" ${x.id===t?.id?'selected':''}>${esc(x.title)}</option>`).join('');
  return `<div class="deskHeading"><div class="headingText">
     ${scoped&&t?`<div class="taskName"><label><h1>${esc(taskTitle||t.title)}</h1>
      ${tasks.length>1?`${icon('down')}<select aria-label="切换作业" onchange="switchTask(this.value)">${options}</select>`:''}</label>
     ${t.paper?'<span class="demoFlag" title="模拟文字测验，复测记录仅供演示">模拟数据</span>':''}</div>
     <div class="taskMeta">${t.subject?`<span>${esc(t.subject)}</span>`:''}<span>提交码 <b>${esc(t.code)}</b></span>${t.deadline?`<span>截止 ${esc(t.deadline.replace('T',' '))}</span>`:''}</div>`:
     `<h1>${S.tab==='studio'?'教学工作台':title}</h1>`}</div>
    ${showTools?`<div class="taskButtons">
      <button class="btn" onclick="openTaskModal()">${icon('plus')}新建作业</button>
      ${t?`<button class="btn red" onclick="openBatch()">${icon('camera')}批量收卷</button>`:''}
      <button class="btn refreshDesk" title="刷新当前作业" aria-label="刷新当前作业" onclick="refreshState()">${icon('refresh')}</button></div>`:''}
    </div>`;
}
function submissionsPanel(){
  const todo=S.tab==='todo', rows=todo?pendingSubs():S.state.subs;
  const buttons=[['all','全部提交',S.state.subs.length],['todo','待处理',pendingSubs().length]];
  return `<div class="submissionHead"><div class="subSwitch">${buttons.map(([key,name,n])=>`<button aria-pressed="${key===S.tab}" onclick="goDesk('${key}')">${name} ${n}</button>`).join('')}</div>
    <button class="quietLink" onclick="goDesk('lessons')">备课与授课 ${icon('arrow')}</button></div>
    ${rows.length?listView(rows):`<section class="card empty"><h3>${todo?'已没有待处理的提交':'还没有收到作业'}</h3>
      <p>${todo?'需要核定、重拍或重新处理的作业会出现在这里。':'学生可以在线提交，老师也可以批量上传纸质作业。'}</p>
      <button class="btn" onclick="${todo?"goDesk('studio')":S.tid?'openBatch()':'openTaskModal()'}">${todo?'返回工作台':S.tid?'批量收卷':'新建作业'}</button></section>`}`;
}
function bookArt(id){
  return `<svg class="bookArt" aria-hidden="true" viewBox="0 0 370 205" fill="none">
    <defs>
      <linearGradient id="${id}-pagesL" x2=".9" y2=".4"><stop stop-color="#faffec"/><stop offset=".72" stop-color="#fafaea"/><stop offset="1" stop-color="#bddfc7"/></linearGradient>
      <linearGradient id="${id}-pagesR" x2="1" y2=".24"><stop stop-color="#a2d7ba"/><stop offset=".24" stop-color="#e7f7d5"/><stop offset="1" stop-color="#fffbe3"/></linearGradient>
      <linearGradient id="${id}-leafHi" x2=".35" y2="1"><stop stop-color="#ecffae"/><stop offset="1" stop-color="#77da95"/></linearGradient>
      <linearGradient id="${id}-leafLo" x2="1" y2=".3"><stop stop-color="#63d89a"/><stop offset="1" stop-color="#0a916b"/></linearGradient>
    </defs>
    <circle cx="194" cy="117" r="104" fill="#8ddf9a" opacity=".1"/>
    <g stroke="#d9ffba" opacity=".25"><circle cx="194" cy="117" r="123"/><ellipse cx="195" cy="118" rx="179" ry="49" transform="rotate(-19 195 118)" stroke-dasharray="3 5"/></g>
    <ellipse cx="192" cy="180" rx="128" ry="12" fill="#053629" opacity=".32"/>
    <path fill="#064d40" d="m45 144 51-40 93 12 95-10 53 43-3 9-137 29-15-1-136-32z"/>
    <path fill="#9cdda2" d="m46 144 47-41 96 13 96-10 52 42-139 31-18-1z"/>
    <path fill="#7eb5a0" d="m60 141 24-30 106 29 106-28 25 35-130 29-131-27z"/>
    <path fill="#d8e9ce" d="m58 138 30-40 102 23 104-17 29 40-132 29-133-28z"/>
    <path fill="#99c2ae" d="m59 139 26-35 105 21 108-15 24 35c-58-1-101 8-131 28-40-22-83-28-132-34"/>
    <path fill="url(#${id}-pagesL)" d="m62 134 32-44c39 0 77 13 96 33l1 49c-33-23-78-36-129-38"/>
    <path fill="url(#${id}-pagesR)" d="m191 172-1-49c26-24 58-31 99-26l29 43c-55-6-93 8-127 32"/>
    <path d="M191 171c16-27 44-46 87-51l-11-30c-33 0-60 12-77 33" fill="#effdd8" opacity=".48"/>
    <g stroke="#68a887" stroke-width="2" stroke-linecap="round" opacity=".43"><path d="M99 107q31 2 64 19m-69-11q36 2 64 18m-68-10q30 2 52 11m72-6q29-15 63-16m-59 23q33-14 65-15m-41 14q25-7 46-6"/></g>
    <path fill="#f2b448" d="M246 147q8-3 17-4l9 24-9-2-5 7z"/>
    <path d="M191 141q-10-42 8-73m-10 45q-6-22-25-32" stroke="#368b59" stroke-width="5" stroke-linecap="round"/>
    <path fill="url(#${id}-leafLo)" d="M185 96c-43 6-62-12-65-43 40-2 65 13 65 43"/>
    <path fill="url(#${id}-leafHi)" d="M120 53c32 6 51 22 65 43-43 6-62-12-65-43"/>
    <path fill="url(#${id}-leafHi)" d="M192 86c-4-36 23-58 72-61-4 48-34 67-72 61"/>
    <path fill="url(#${id}-leafLo)" d="M192 86q30-41 72-61c-4 48-34 67-72 61"/>
    <path fill="#ffdb82" d="m98 27 3 11 10 3-10 3-3 11-3-11-10-3 10-3zM289 62l2 8 8 2-8 2-2 8-2-8-8-2 8-2z"/>
    <circle cx="68" cy="86" r="3" fill="#ebffc2"/><circle cx="322" cy="92" r="3.5" fill="#d5ee85"/>
  </svg>`;
}
function sequence(d){
  const subs=S.state.subs, submitted=new Set(subs.map(x=>x.no)).size;
  const n=S.state.students.length, todo=pendingSubs().length, p=d.points[0];
  const processing=subs.filter(x=>x.status==='grading'||x.verify==='pending').length;
  const l=d.lessons, draft=l.find(x=>!x.taught), active=l.find(x=>x.taught&&x.done<x.n);
  const due=l.find(x=>x.due), atRisk=l.find(x=>x.eligible), taught=l.find(x=>x.taught);
  const dueCount=l.reduce((sum,x)=>sum+x.due,0);
  const next=l.find(x=>x.completed<x.n&&x.taught)||taught;
  const review="goDesk('todo')", showAll="goDesk('all')", courses="goDesk('lessons')", recall="goDesk('recall')";
  const enter=(x,page='course')=>`openLesson(${x.id},false,'${page}')`;
  const first=S.tid?submitted?showAll:'openBatch()':'openTaskModal()';
  const start='compose(0)';
  const steps=[
    ['收卷',S.tid?submitted+' / '+n+' 人':'待建作业',first,submitted>0&&submitted>=n],
    ['批改',todo?todo+' 份待处理':processing?processing+' 份处理中':d.people.length+' 人定稿',todo?review:showAll,d.people.length&&!todo&&!processing],
    ['备课',l.length?l.length+' 节课':d.points.length+' 个考点',courses,l.length],
    ['授课',taught?l.filter(x=>x.taught).length+' 节开课':'待开课',draft?enter(draft):active?enter(active):taught?enter(taught):courses,!!taught],
    ['复测',dueCount?dueCount+' 人次到期':atRisk?'待回练':taught?'查看进度':'未开始',due?enter(due,'paper'):atRisk?enter(atRisk,'follow'):recall,false]
  ];
  let nextAction;
  if(!S.tid)nextAction=[0,'先布置一份作业','设置学科和截止时间，学生在线提交或由老师拍照收卷。','新建作业',first];
  else if(!n)nextAction=[0,'班级还没有学生',S.state.view?.admin?'创建学生账号后，就可以按学号收卷。':'请联系管理教师添加学生。',S.state.view?.admin?'管理账号':'我的班级',S.state.view?.admin?'openAccountModal()':"goDesk('class')"];
  else if(todo)nextAction=[1,`${todo} 份提交需要核对`,d.quality.pending?`其中有 ${d.quality.pending} 道题待核定。请查看原卷，再确认结果。`:'请核对提交状态，处理拍摄不清或批改异常的作业。','去处理',review];
  else if(!submitted)nextAction=[0,'开始收卷','可以拍照批量收卷，也可以让学生用提交码交作业。','批量收卷',first];
  else if(!p&&!l.length)nextAction=[1,processing?'正在批改作业':'查看提交情况','定稿后，这里会按出错人数列出建议讲解的考点。','查看提交',showAll];
  else if(draft)nextAction=[3,`准备授课 · ${draft.point}`,`计划 ${draft.planned} 授课。核对课件后，开课并发送当堂练习。`,'课件与开课',enter(draft)];
  else if(due)nextAction=[4,`${due.point} · 复测到期`,`${due.due} 人到期未交。可以打印练习，收卷后登记结果。`,'登记复测',enter(due,'paper')];
  else if(atRisk)nextAction=[4,`下一课的前 3 分钟`,`${atRisk.point} 有 ${atRisk.eligible} 人需要回练。换一道题，再检验一次。`,'安排回练',`warmupEditor(${atRisk.id})`];
  else if(active)nextAction=[3,`收取当堂练习`,`${active.point} 已收 ${active.done} / ${active.n} 份。纸笔结果请在这里登记。`,'登记结果',enter(active,'paper'),'打开课件',enter(active)];
  else if(next)nextAction=[4,`${next.point} · 课后跟进`,`${next.n} 名学生中，${next.completed} 人已完成三轮练习。查看每名学生的作答变化。`,'查看进度',enter(next,'follow')];
  else nextAction=[2,p.wrong?`优先讲评 · ${p.point}`:'准备拓展练习',p.wrong?`${p.affected} 人在这个考点出错，主要错因是${p.cause}。`:'已定稿题目全部答对，可以选择考点准备挑战题。','备课与生成 PPT',start,'讲评提纲','openPrint()'];
  const [stage,title,note,label,action,other,link]=nextAction;
  const briefing=mentor.hero();
  return `<section class="journey">
    <div id="mentorHero">${briefing}</div>
    <div class="defaultNext" ${briefing?'hidden':''}>
    <div class="nextAction">${bookArt("task")}<div class="focusText">
      <h2>${esc(title)}</h2><p>${esc(note)}</p><div class="row"><button class="btn" onclick="${action}">${label} ${icon('arrow')}</button>
      ${other?`<button class="glass" onclick="${link}">${other}</button>`:''}</div></div></div>
    </div>
    <nav class="journeySteps" aria-label="本次作业教学进度">${steps.map(([name,count,onclick,done],i)=>`<button class="phase ${stage===i?'current':done?'passed':''}" onclick="${onclick}" ${stage===i?'aria-current="step"':''}>
      <i>${done&&stage!==i?icon('check'):i+1}</i><span><b>${name}</b><small>${count}</small></span></button>`).join('')}</nav>
  </section>`;
}
function topicList(d,all){
  const points=all?d.points:d.points.slice(0,4);
  return `<section class="card topicList"><div class="panelTitle">${icon('bars')}<h3>${all?'选择备课考点':'易错考点'}</h3><div class="spacer"></div>
    ${S.tid?`<button class="quietLink" onclick="openPrint()">${icon('export')}讲评提纲</button>`:''}</div>
    ${points.length?`<div class="topicLabels"><span>考点 / 错因</span><span>错误率</span><span>出错人数</span><span></span></div>
      ${points.map((p,i)=>`<div class="topicItem"><span><b>${esc(p.point)}</b><small>${p.wrong?esc(p.cause):'全部答对'}</small></span>
        <span class="pointRate">${rate(p.rate)}<i><em style="width:${p.rate}%"></em></i></span><span>${p.affected} 人</span>
        <button class="btn sm line" aria-label="为${esc(p.point)}备课" onclick="compose(${i})">备课</button></div>`).join('')}
      ${!all&&points.length<d.points.length?`<button class="quietLink" onclick="goDesk('lessons')">全部 ${d.points.length} 个考点 ${icon('arrow')}</button>`:''}`:
    '<p class="deskBlank">暂无定稿结果</p>'}</section>`;
}
function courseList(d,all){
  const list=all?d.lessons:d.lessons.slice(0,3);
  return `<section class="card courseList"><div class="panelTitle">${icon('screen')}<h3>讲评课</h3>
    <div class="spacer"></div>${all?`<button class="quietLink" onclick="goDesk('recall')">全部授课进度 ${icon('arrow')}</button>`:`<button class="quietLink" onclick="goDesk('lessons')">备课与授课 ${icon('arrow')}</button>`}</div>
    ${list.map(l=>{
      const status=!l.taught?'已备课':l.due?'复测到期':l.eligible?'待回练':l.done<l.n?'已开课':l.completed===l.n?'三轮完成':'复测中';
      return `<div class="courseCard"><button class="courseOpen" onclick="openLesson(${l.id})"><b>${esc(l.point)}</b>
        <small>${!l.taught?'计划 '+esc(l.planned):l.due?l.due+' 人到期':l.eligible?l.eligible+' 人需回练':l.done<l.n?`当堂已交 ${l.done}/${l.n}`:`三轮已交 ${l.completed}/${l.n}`}</small></button>
        <span class="tag ${l.due||l.eligible?'warn':'green'}">${status}</span>
        <button class="courseGo" onclick="openLesson(${l.id})" aria-label="查看${esc(l.point)}讲评课">${icon('right')}</button>
        ${all?`<div class="courseButtons">
          <a href="/api/lesson/${l.id}/slides.pptx" download class="quietLink">${icon('export')}下载 PPT</a>
          <button class="quietLink" onclick="openLesson(${l.id})">${l.taught?'授课投屏':'查看并开课'}</button>
          ${l.taught?`<button class="quietLink" onclick="openLesson(${l.id},false,'paper')">登记结果</button>
          <button class="quietLink" onclick="openLesson(${l.id},false,'follow')">复测跟进</button>`:''}</div>`:''}</div>`;
    }).join('')||`<div class="deskBlank">${d.points.length?'暂无讲评课':'暂无讲评课'}
    ${d.points.length?`<button class="quietLink" onclick="compose(0)">${icon('plus')}备第一节课</button>`:''}</div>`}
    ${!all?`<button class="recallEntry" onclick="goDesk('recall')"><i>${icon('seed')}</i><span><b>复测追踪</b></span>${icon('right')}</button>`:''}
    ${d.example&&S.state.task?.paper?`<button class="quietLink sampleLink" onclick="openLesson(${d.example.id},true)">${icon('bars')}三轮模拟结果 · ${esc(d.example.point)}</button>`:''}
    </section>`;
}
function lessonPanel(){
  if(S.tab==='recall')return recallHome();
  if(!S.tid&&['studio','lessons'].includes(S.tab)){
    const first=S.state.view.admin&&!S.state.students.length;
    return `<section class="newRoom">
      ${bookArt('welcome')}
      <h2>${first?'班级还没有学生':'暂无作业'}</h2>
      <div class="row">${first?`<button class="btn red" onclick="openAccountModal()">${icon('plus')}添加学生</button>`:''}
      <button class="btn ${first?'':'red'}" onclick="openTaskModal()">${icon('book')}新建作业</button></div>
    </section>`;
  }
  if(!S.desk){
    if(!S.deskError)setTimeout(loadDesk,0);
    return `<div class="card empty">${S.deskError?'读取失败 <button class="btn" onclick="loadDesk()">重试</button>':'正在整理教学记录…'}</div>`;
  }
  const d=S.desk;
  if(S.tab==='week')return weekView(d.week);
  if(S.tab==='quality')return qualityView(d.quality);
  const all=S.tab==='lessons';
  return `${all?'<button class="btn red mentorPrep" onclick="mentor.open()">按全班学情备课</button>':sequence(d)}
    <div class="deskGrid">${topicList(d,all)}${courseList(d,all)}</div>
    ${d.points.length?`<details class="card heatFold" ontoggle="if(this.open&&!this.querySelector('.heat'))this.insertAdjacentHTML('beforeend',heatView(S.desk))">
      <summary>${icon('grid')}知识点热力图 <small>${d.people.length} 人 · ${d.points.length} 个考点</small>${icon('down')}</summary></details>`:''}`;
}
async function loadDesk(){
  const session=S,tid=S.tid,version=S.deskVersion||0;
  if(!session.role||session.role!=='teacher'||session.loadingDesk===version)return;
  session.loadingDesk=version;
  try{
    const d=await api(studioPath());
    if(S!==session||tid!==S.tid||version!==(S.deskVersion||0)) return;
    S.desk=d;S.deskAt=Date.now();S.deskError=false;
  }catch(e){session.deskError=true;toast(e.message)}
  finally{if(session.loadingDesk===version) session.loadingDesk=null}
  if(S===session&&['studio','lessons','quality','week'].includes(S.tab)){
    const view=$('deskView');
    if(view)view.innerHTML=lessonPanel();else render();
  }
}
function clearDesk(){
  S.desk=null;S.deskError=false;S.deskVersion=(S.deskVersion||0)+1;
}
function heatView(d){
  return `<section class="heat"><div class="row">
    <div class="legend"><span>全对</span><span>部分答对</span><span>全错</span><span>无记录</span></div></div>
    <p class="muted">每人最近一次有效提交，待核定及复核中暂不统计 · 格内为答对数 / 总题数。点考点备课，点格子查看原卷。</p>
    ${d.points.length?`<div class="heatScroll" tabindex="0"><table><thead><tr><th>学生</th>
      ${d.points.map((p,i)=>`<th><button onclick="compose(${i})">${esc(p.point)} <small>${p.affected} 人错 ${icon("right")}</small></button></th>`).join('')}</tr></thead>
      <tbody>${d.people.map(s=>`<tr><th>${esc(s.name)}<small>${esc(s.no)}</small></th>
        ${d.points.map(p=>{
          const c=s.cells[p.point];
          return c?`<td><button class="heat-${!c.wrong?'all':c.wrong===c.total?'miss':'half'}" onclick="openSub(${c.sid})" title="${esc(p.point)} · ${c.wrong?'错题 '+esc(c.numbers.join('、')):'全对'}">${c.total-c.wrong}/${c.total}</button></td>`:'<td>—</td>';
        }).join('')}</tr>`).join('')}</tbody></table></div>`:'<div class="empty">暂无已定稿的考点数据</div>'}</section>`;
}
function kpis(rows){
  return `<div class="kpis">${rows.map(([title,n,unit])=>`<div><span>${title}</span><b>${value(n)}</b><small>${unit||''}</small></div>`).join('')}</div>`;
}
function qualityView(q){
  const tr=q.trial||{};
  return `<section class="card report"><div class="row"><h3>本次批改质量</h3><div class="spacer"></div><button class="btn sm" onclick="loadDesk()">刷新</button>
    <button class="btn red" onclick="blindSample()" ${!S.tid?'disabled':''}>随机盲评</button></div>
    ${kpis([['已判题次',q.total,'含重复提交，不含复核中'],['教师核定',q.fixed,'改判 '+q.changed+' 题'],['核定题改判率',rate(q.changed_rate),'仅已核定的题目'],['判读分歧',q.disagree,'含题号差异']])}
    <p>待核定 ${q.pending} 题　·　复核异常 ${q.failures} 份　·　单次判读 ${q.single} 份</p>
    ${q.reasons.map(([reason,count])=>`<div class="band"><span>${esc(reason)}</span><progress value="${count}" max="${q.pending}"></progress><b>${count} 题</b></div>`).join('')}
    <h3>独立抽检</h3><p class="muted">先看原卷，独立判定，再与历史判读对比。每题只计一次，旧记录缺少初判时不参与。抽检不直接改分。</p>
    ${kpis([['有效样本',q.evaluated,'题'],['初判一致率',rate(q.first),'与教师盲评对比'],['末次判读一致率',rate(q.agreement),'不含教师改判'],['自动定稿一致率',rate(q.auto_rate),q.auto_n+' 题']])}
    <p>初次出分耗时（含排队）　中位数 ${value(q.median)} 秒　P95 ${value(q.p95)} 秒　共 ${q.measured} 份</p>
    <button class="btn line" onclick="saveReport()">导出评测记录</button>
    </section><section class="card report"><h3>课堂试用记录</h3>
    <p class="muted">请按相同工作量实测，辅助批改含收卷、核定与整理耗时。金额按服务账单填写。</p>
    <form oninput="this.dataset.edited=1" id="trialForm" onsubmit="saveTrial(event)"><div class="three">
    ${[['manual','传统批改 / 分钟'],['assisted','辅助批改 / 分钟'],['cost','本次费用 / 元']].map(([key,label])=>`<label class="f"><span>${label}</span><input name="${key}" type="number" min="0" step="0.01" max="100000" value="${tr[key]??''}" required></label>`).join('')}</div>
    <label class="f"><span>测试条件与局限</span><input type="text" maxlength="300" name="note" value="${esc(tr.note)}" placeholder="填写份数、题型、异常情况等"></label>
    <button class="btn red" ${!S.tid?'disabled':''}>保存实测</button>　${tr.manual?`节省时间 ${Math.round((1-tr.assisted/tr.manual)*1000)/10}%`:''}</form></section>`;
}
async function saveTrial(e){
  e.preventDefault();
  const data=Object.fromEntries(new FormData(e.target));
  for(const k of ['manual','assisted','cost'])data[k]=Number(data[k]);
  try{await postJSON(studioPath()+'/trial',data);toast('已保存');loadDesk()}catch(err){toast(err.message)}
}
function saveReport(){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify({room:S.state.view?.roomName,subject:S.state.view?.subject,task:S.state.task?.title,at:new Date().toISOString(),quality:S.desk.quality,week:S.desk.week},null,2)],{type:'application/json'}));
  a.download='知芽-评测与周报.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
function weekView(w){
  return `<section class="card report" id="weekSheet"><div class="row"><h3>知芽 · 教学周报　${esc(S.state.view?.roomName)} ${esc(S.state.view?.subject)}</h3><div class="spacer"></div>
    <button class="btn sm" onclick="loadDesk()">更新</button><button class="btn red" onclick="window.print()">打印 / 存 PDF</button></div>
    ${S.state.view?.room===2?'<p>含模拟测验与复测记录，仅供演示。</p>':''}
    <p>${w.start} 至 ${w.end}　·　全班近七天已定稿作业，每人每项取最近一次有效提交</p>
    ${kpis([['参与人数',w.people,'人'],['作业',w.tasks,'项'],['定稿',w.subs,'份'],['平均分',w.average,'百分制']])}
    <h3>本周教学观察</h3><p>${w.subjects.map(([k,n])=>esc(k)+' '+n+' 份').join('　')||'暂无定稿数据'}</p>
    <p>教师核定 ${w.reviewed} 题次，收到练习和复测 ${w.attempts} 份，其中答对 ${w.hits} 份。</p>
    <h3>易错考点</h3>${w.weak.map(([p,n])=>`<div class="band"><span>${esc(p)}</span><progress max="${w.weak[0][1]}" value="${n}"></progress><b>${n} 次</b></div>`).join('')||'<p>暂无错题记录</p>'}
    <div class="advice"><b>下一步教学建议</b><p>${w.weak.length?'优先回讲「'+esc(w.weak[0][0])+'」，从典型错因切入。安排当堂练习，再对照两轮复测结果，跟进仍有困难的学生。':'可安排一次小测，收集下一轮教学反馈。'}</p></div></section>`;
}
function panel(title,body,kind='desk'){
  $('modal').dataset.kind=kind;
  $('modal').innerHTML=`<div class="modal-h"><h3>${esc(title)}</h3><div class="spacer"></div><button class="btn sm" onclick="closeModal()">关闭</button></div>`+body;
  $('mask').classList.add('on');$('mask').scrollTop=0;
}
async function blindSample(){
  try{
    const {sample:r}=await api(studioPath()+'/sample');
    if(!r)return toast('没有可抽检的新题目');
    panel('独立盲评',`<div class="advice">第 ${esc(r.no)} 题 · ${esc(r.point)}<p>识别作答　${esc(r.answer)}</p></div>
      ${r.photo?`<img class="auditPic clickable" decoding="async" alt="原卷" data-sheet="/uploads/${encodeURIComponent(r.photo)}" onclick="viewPhoto(this.dataset.sheet)">`:'<p>文字作业，请对照原题独立判断。</p>'}
      <div class="row"><button class="btn red" onclick="labelSample(${r.id},true)">判对</button>
      <button class="btn" onclick="labelSample(${r.id},false)">判错</button><button class="btn" onclick="blindSample()">无法判定，换题</button></div>`);
  }catch(e){toast(e.message)}
}
async function labelSample(id,correct){
  try{
    const j=await postJSON(studioPath()+'/sample',{id,correct});
    panel('抽检已记录',`<p>${j.match?'与末次判读一致':'与末次判读不一致，建议查看原卷并核定'}。原作业分数未改变。</p>
      <div class="row"><button class="btn red" onclick="blindSample()">继续抽检</button><button class="btn" onclick="openSub(${j.sid})">查看作业</button></div>`);
    loadDesk();
  }catch(e){toast(e.message)}
}

// 教师批量收卷。文件名匹配仅作建议，提交前由教师确认。原图留在本地。
let batch=[],sending=false;
function releaseBatch(){
  for(const r of batch) URL.revokeObjectURL(r.url);
  batch=[];
}
function openBatch(){
  if(!S.state.students.length)return S.state.view?.admin?openAccountModal():toast("请管理教师先添加学生");
  releaseBatch();
  panel('批量收卷 · '+S.state.task.title,`<div class="drop">
    <div>${icon('camera')}</div><b>每张照片对应一位学生的一页作业</b>
    <p>可多次拍摄，也可一次选择多张。按文件名中的完整学号或姓名预匹配。</p>
    <div class="row center"><button class="btn red" onclick="$('bFiles').click()">选择照片</button>
    <button class="btn" onclick="$('bCamera').click()">拍一张</button></div>
    <input hidden type="file" multiple accept="image/*" id="bFiles" onchange="appendSheets(this)">
    <input hidden type="file" accept="image/*" capture="environment" id="bCamera" onchange="appendSheets(this)"></div>
    <div class="row batchBar">遮盖卷首 <select aria-label="遮盖卷首" id="maskTop" onchange="updateMask(this.value)">
    <option value="0">不遮盖</option><option value="6">顶部 6%</option><option value="10">顶部 10%</option><option value="15">顶部 15%</option><option value="20">顶部 20%</option></select>
    <span class="muted">照片将交给外部服务批改。灰色区域的原图内容不会上传，请遮住身份信息，保留题目。</span></div>
    <div id="batchList"></div><div class="batchFoot"><label><input type="checkbox" id="confirmBatch"> 已核对学生与遮盖范围</label>
    <button class="btn red" id="sendBatch" onclick="sendSheets()">开始批改</button></div>`,'batch');
}
function appendSheets(input){
  if(sending)return;
  for(const file of input.files){
    if(batch.length>=60){toast('每批最多 60 张');break}
    const key=file.name.replace(/\.[^.]+$/,'').trim();
    const hits=S.state.students.filter(s=>[s.username,s.name].includes(key));
    batch.push({file,url:URL.createObjectURL(file),uid:hits.length===1?hits[0].uid:0,status:''});
  }
  input.value='';paintBatch();
}
function updateMask(percent){
  $('confirmBatch').checked=false;
  $('batchList').querySelectorAll('.sheetThumb i').forEach(i=>i.style.height=Number(percent)+'%');
}
function paintBatch(){
  if(!$('batchList'))return;
  $('confirmBatch').checked=false;
  $('batchList').innerHTML=batch.map((r,i)=>`<div class="sheet">
    <button class="sheetThumb" onclick="viewPhoto(batch[${i}].url)" aria-label="核对本地原图"><img loading="lazy" decoding="async" alt="" src="${r.url}"><i style="height:${Number($('maskTop').value)}%"></i></button>
    <div><b>${esc(r.file.name)}</b><small id="bs${i}">${esc(r.status)}</small>
    <select aria-label="选择学生" ${r.sid?'disabled':''} onchange="batch[${i}].uid=+this.value;$('confirmBatch').checked=false"><option value="0">选择学生</option>
    ${S.state.students.map(s=>`<option value="${s.uid}" ${r.uid===s.uid?'selected':''}>${esc(s.username)} · ${esc(s.name)}</option>`).join('')}</select></div>
    ${r.sid?icon('check'):`<button class="btn sm" onclick="URL.revokeObjectURL(batch[${i}].url);batch.splice(${i},1);paintBatch()">移除</button>`}</div>`).join('');
  $('sendBatch').textContent='开始批改 · '+batch.filter(r=>!r.sid).length+' 张';
}
async function preparePhoto(source,top=0){
  const image=new Image();
  image.src=source.url;
  try{await image.decode()}catch{throw new Error("图片读取失败")}
  const result=checkPhoto(image);
  if(!Number.isFinite(result.score)||result.score<60)return result;
  const canvas=document.createElement("canvas");
  try{
    const scale=Math.min(1,1900/Math.max(image.width,image.height));
    canvas.width=Math.round(image.width*scale);canvas.height=Math.round(image.height*scale);
    const ctx=canvas.getContext('2d');
    ctx.drawImage(image,0,0,canvas.width,canvas.height);
    ctx.fillStyle='#b5c2bd';ctx.fillRect(0,0,canvas.width,Math.ceil(canvas.height*top/100));
    result.blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('图片处理失败')),'image/jpeg',.88));
    return result;
  }finally{canvas.width=canvas.height=0}
}
async function sendSheets(){
  if(sending||!batch.length)return;
  if(batch.some(r=>!r.uid))return toast('请为每张照片选择学生');
  if(new Set(batch.map(r=>r.uid)).size!==batch.length)return toast('本批中有重复学生，请分批提交不同版本');
  if(!$('confirmBatch').checked)return toast('请先核对学生与遮盖范围');
  const top=Number($('maskTop').value),tid=S.tid;
  sending=true;
  $('modal').querySelectorAll('input,button,select').forEach(b=>b.disabled=true);
  for(const [i,r] of batch.entries()){
    if(r.sid)continue;
    $('bs'+i).textContent='本地检查中…';
    try{
      const q=await preparePhoto(r,top);
      if(!Number.isFinite(q.score)||q.score<60)throw new Error(q.issues.join('、')||'照片不清晰，请重拍');
      const fd=new FormData();
      fd.append('photo',q.blob,'sheet.jpg');
      fd.append('quality',q.score);fd.append('task_id',tid);fd.append('student_id',r.uid);
      const j=await api('/api/submit',{method:'POST',body:fd});
      r.sid=j.sid;r.status='已收卷 · 前方 '+j.ahead+' 份';
    }catch(e){r.status=e.message||'上传失败'}
    $('bs'+i).textContent=r.status;
  }
  sending=false;
  const n=batch.filter(r=>r.sid).length;
  $('modal').querySelectorAll('input,button,select').forEach(b=>b.disabled=false);
  if(n===batch.length){closeModal();S.tab='all'}else paintBatch();
  toast('已收卷 '+n+' 份，未提交的照片可单独重试');await refreshState(tid);
}

async function compose(idx){
  const session=S,d=S.desk,p=d.points[idx],tid=S.tid;
  const tiers=[0,0,0];
  for(const s of d.people){
    const c=s.cells[p.point];if(c)tiers[!c.wrong?2:c.wrong*2>=c.total?0:1]++;
  }
  panel('备课 · '+p.point,'<div class="empty" id="preparing">正在挑选典型错题…</div>');
  const placeholder=$('preparing'),url='/api/studio/'+tid+'/lesson';
  let x;
  try{x=(await postJSON(url,{point:p.point,inspect:true})).example}
  catch(e){if(placeholder.isConnected){closeModal();toast(e.message)}return}
  if(S!==session||!placeholder.isConnected)return;
  panel('备课 · '+p.point,`<div class="composeInfo"><b>${p.affected} 人在本考点出错 · ${esc(p.cause)}</b>
    <p>先核对匿名例题，生成解法和五道新题。保存后可下载授课 PPT、投屏或打印。确认开课时才给学生发题。</p>
    <button id="suggest" class="btn red">生成解法与五道练习</button></div>
    <form id="draft">
    <h3>01　从本班作答出发</h3>
    <p class="muted">${x.number?'第 '+esc(x.number)+' 题有 '+x.count+' 人出错。':'请补充一道代表性例题。'}仅自动带入多人重复的误答。请核对题干、答案，去除姓名等个人信息。</p>
    <label class="f">投屏例题<textarea maxlength="300" name="stem" required placeholder="原卷没有可用题干，请在此补充">${esc(x.stem||'')}</textarea></label>
    <div class="draftCard"><label>匿名误答（选填）<input name="wrong" maxlength="100" value="${esc(x.wrong||'')}"></label>
    <label>正确答案<input name="answer" required maxlength="100" value="${esc(x.answer||'')}"></label></div>
    <h3>02　讲清关键步骤</h3>
    <label class="f">课件讲解与验证方法<textarea name="guide" maxlength="500" required placeholder="写明解题过程，也可点击上方按钮生成"></textarea></label>
    <h3>03　当堂练习与复习</h3>
    <p class="muted">错一半及以上练基础，少于一半练巩固，全对做挑战。后两题仅在到期时发放。两次间隔通常为 3 天和 4 天，答错缩到 1 天，没把握但答对缩到 2 天。</p>
    ${levels.map((name,i)=>`<div class="draftCard"><b>${name} ${i<3?'· '+tiers[i]+' 人':'· 不放进课件'}</b>
      <input type="text" name="q${i}" maxlength="300" aria-label="${name}题干" required placeholder="填写题干，或点击上方生成">
      <input type="text" name="a${i}" maxlength="100" aria-label="${name}答案" required placeholder="唯一短答案"></div>`).join('')}
    <label class="f">计划授课日期<input type="date" name="planned" value="${d.today}" required></label>
    <button class="btn red block">保存备课，生成授课 PPT</button></form>`,'compose');
  const f=$('draft'),gen=$('suggest');
  const source=()=>Object.fromEntries(['stem','answer','wrong'].map(k=>[k,f.elements[k].value.trim()]));
  gen.onclick=async()=>{
    if(Array.from(f.elements).some(i=>/^[qa]\d$/.test(i.name)&&i.value)&&!confirm('替换当前解法和练习？'))return;
    gen.disabled=true;gen.textContent='正在准备讲解与五道题…';
    try{
      const j=await postJSON(url,{point:p.point,draft:true,example:source()});
      if(!f.isConnected)return;
      f.elements.guide.value=j.guide;
      j.cards.forEach((card,i)=>{f.elements['q'+i].value=card.q;f.elements['a'+i].value=card.a});
      toast('请核对解法和答案，再保存备课');
    }catch(e){toast(e.message)}
    finally{gen.disabled=false;gen.textContent='重新生成'}
  };
  f.onsubmit=async e=>{
    e.preventDefault();if(gen.disabled||f.busy)return;
    const vals=Object.fromEntries(new FormData(f));f.busy=true;
    try{
      const data=await postJSON(url,{point:p.point,prepare:true,example:source(),planned:vals.planned,guide:vals.guide,cards:levels.map((_,i)=>({q:vals['q'+i],a:vals['a'+i]}))});
      if(S===session&&f.isConnected)updateLessons(data.id);
    }catch(err){toast(err.message)}finally{f.busy=false}
  };
}
function followUp(l,due){
  const retry=l.people.filter(s=>s.history.length&&!s.history.at(-1).correct);
  const recovered=l.people.filter(s=>s.original<s.total && s.history.at(-1)?.correct);
  const line=(label,list)=>`<p><b>${label} · ${list.length} 人</b>　${list.map(s=>esc(s.name)+' ('+esc(s.no)+')').join('、')||'暂无'}</p>`;
  return `<details class="advice"><summary>课后跟进　需辅导 ${retry.length} 人 · 到期未交 ${due.length} 人</summary>
    ${line('最近一次仍答错',retry)}${line('原来出错，最近答对',recovered)}${line('到期未交',due)}</details>`;
}
async function reviewPractice(id,correct){
  if(paperCount())return toast('请先保存纸笔登记');
  if(!confirm('确认改为“'+(correct?'答对':'答错')+'”？将保留本次改判记录。'))return;
  const lid=lesson.id;
  try{
    await postJSON('/api/lesson/'+lid+'/review',{id,correct});
    updateLessons(lid,'review');
  }catch(e){toast(e.message)}
}
function matched(l,step){
  const group=l.people.filter(s=>s.history.length>step);
  const missed=group.filter(s=>s.original<s.total);
  return {n:group.length,affected:missed.length,corrected:missed.filter(s=>s.history[step].correct).length,
    hits:group.filter(s=>s.history[step].correct).length};
}
function lessonPane(name){
  const root=$('modal');
  for(const el of root.querySelectorAll('[data-pane]'))el.hidden=el.dataset.pane!==name;
  for(const b of root.querySelectorAll('[data-page]'))b.setAttribute('aria-pressed',String(b.dataset.page===name));
  $('mask').scrollTop=0;
}
function paperCount(){
  const f=$('paperForm');
  if(!f)return 0;
  const n=Array.from(f.querySelectorAll('select')).filter(s=>s.value).length;
  if($('savePaper'))$('savePaper').textContent=n?'保存 '+n+' 人':'保存登记';
  return n;
}
function filterLesson(input){
  const q=input.value.trim().toLowerCase();
  const pane=input.closest('[data-pane]');
  let n=0;
  for(const row of pane.querySelectorAll('.lessonRow')){
    row.hidden=!row.firstElementChild.textContent.toLowerCase().includes(q);
    if(!row.hidden)n++;
  }
  pane.querySelector('.noMatch').hidden=n>0;
}
function lessonSearch(){
  return `<input class="lessonSearch" type="text" placeholder="搜索姓名或学号" aria-label="搜索姓名或学号" oninput="filterLesson(this)"><p class="muted noMatch" hidden>没有匹配的学生</p>`;
}
let lesson=null;
async function openLesson(id,showChart=false,page='course'){
  const session=S;
  panel('讲评课','<div class="empty" id="lessonLoading">正在读取练习记录…</div>');
  const placeholder=$('lessonLoading');
  try{
    const l=await api('/api/lesson/'+id);
    if(session!==S||!placeholder.isConnected)return;
    lesson=l;
    const today=l.today;
    const due=l.people.filter(p=>l.taught&&(p.step<3||p.warmup)&&p.due<=today);
    const sections=[['course','课件与授课'],['paper','纸笔登记'],['review','作答核对'],['follow','复测跟进']];
    const answers=l.people.reduce((n,p)=>n+p.history.length,0);
    panel(l.point+' · 讲评课',`
      ${l.taught?`<nav class="lessonTabs" aria-label="讲评课操作">${sections.map(([key,title])=>`<button data-page="${key}" onclick="lessonPane('${key}')">${title}</button>`).join('')}</nav>`:''}
      <section data-pane="course">${lessonHeader(l)}
      ${l.example?.brief?mentor.plan(l):''}
      <div class="row"><button class="btn" onclick="printLesson()">${l.taught?'打印到期练习':'打印当堂练习'}</button>
      ${l.taught?`<button class="btn" onclick="lessonPane('paper')">纸笔登记 · ${due.length} 人</button>`:''}</div>
      <h3 class="sectionTitle">讲解要点</h3>
      <p>${esc(l.guide)}</p>
      <details><summary>查看分层与复测题目</summary>${l.cards.map((c,i)=>`<div class="advice"><b>${levels[i]}</b>　${esc(c.q)}<p>参考答案　${esc(c.a)}</p></div>`).join('')}</details>
      </section>
      <section data-pane="follow">
      <div class="row"><h3>三轮练习</h3><div class="spacer"></div><button class="btn sm" onclick="project(4)">匿名追踪图</button></div>
      <div class="rounds">${stages.map((name,i)=>{
        const r=matched(l,i);
        return `<div><small>${name} · 答对 / 已交</small><b>${r.hits} / ${r.n}</b>原错学生答对 ${r.corrected}/${r.affected}</div>`;
      }).join('')}</div>
      <p class="muted">原错学生指发布时该考点有错题、且本轮已作答的人。各轮题目不同，数据用于跟进。</p>
      ${recovery(l)}${followUp(l,due)}
      </section>
      <section data-pane="review">
        <div class="row"><h3>作答记录 · ${answers} 份</h3><div class="spacer"></div>
        <button class="btn sm" onclick="if(!paperCount()||confirm('刷新会清除未保存的纸笔登记，继续吗？'))openLesson(${id},false,'review')">刷新结果</button></div>
        ${answers?lessonSearch():''}
        ${l.people.map(s=>s.history.map(h=>`<div class="lessonRow"><span>${esc(s.name)} · ${esc(s.no)}<small>${stages[h.step]||(cardFor(l,s,h).parent?'延时验证':'课前回练')} · ${h.via} ${signalNames[h.confidence]||''} ${h.reviewed?'· 已改判':''}</small></span>
          <span>${h.via==='纸笔'?'请核对纸质原卷':esc(h.response)}<small>参考　${esc(cardFor(l,s,h).a)}</small></span>
          <button class="btn sm" onclick="reviewPractice(${h.id},${!h.correct})">${h.correct?'判为错':'判为对'}</button></div>`).join('')).join('')||'<p>尚未收到作答</p>'}
      </section>
      <section data-pane="paper">
      <form id="paperForm" onchange="paperCount()"><div class="row paperBar"><h3>待录 ${due.length} 人</h3><div class="spacer"></div>
        ${due.length?'<button type="button" class="btn sm" onclick="printLesson()">打印练习</button><button class="btn red sm" id="savePaper">保存登记</button>':''}</div>
        ${lessonSearch()}
      ${[...due,...l.people.filter(s=>!due.includes(s))].map(s=>`<div class="lessonRow"><span><b>${esc(s.name)} · ${esc(s.no)}</b>
        <small>${levels[s.level]} · 原答对 ${s.original}/${s.total}</small></span>
        <span>${s.history.map(h=>`<span class="tag ${h.correct?'green':'warn'}" title="${esc(h.at)} ${esc(h.via)}">${h.correct?'对':'错'}</span>`).join(' ')}</span>
        ${due.includes(s)?`<label>${s.step?(stages[s.step]||(s.delayed?'验证':'回练')):levels[s.level]} <select name="u${s.uid}"><option value="">未录</option><option value="1">答对</option><option value="0">答错</option><option value="1:guess">没把握却答对</option><option value="0:sure">有把握却答错</option></select></label>`:`<span>${s.step>=3&&!s.warmup?s.signal:s.due+' 复测'}</span>`}</div>`).join('')}</form></section>`,'lesson');
    lessonPane(!l.taught?'course':showChart?'follow':page);
    if(showChart)project(4);
    $('paperForm').onsubmit=async e=>{
      e.preventDefault();if(e.target.busy)return;const form=new FormData(e.target);
      const rows=due.filter(s=>form.get('u'+s.uid)).map(s=>({uid:s.uid,step:s.step,correct:form.get('u'+s.uid).startsWith('1'),confidence:form.get('u'+s.uid).split(':')[1]||''}));
      if(!rows.length)return toast('请至少登记一位学生');
      e.target.busy=true;
      try{await postJSON('/api/lesson/'+id+'/paper',{rows});if(e.target.isConnected){toast('已登记 '+rows.length+' 人');updateLessons(id,'paper')}}catch(err){toast(err.message)}finally{e.target.busy=false}
    };
  }catch(e){if(session===S&&placeholder.isConnected){closeModal();toast(e.message)}}
}
function printLesson(){
  const l=lesson,rows=l.people.filter(s=>!l.taught||((s.step<3||s.warmup)&&s.due<=l.today));
  if(!rows.length)return toast('暂无到期的练习');
  const box=document.createElement('div');box.id='lessonPrint';
  box.innerHTML=rows.map(s=>`<section><h2>${esc(l.point)}　${s.step?(stages[s.step]||(s.delayed?'验证':'回练')):'当堂练习'}</h2>
    <p>学号 ${esc(s.no)}　日期 __________</p><p>${esc(cardFor(l,s).q)}</p><div>作答</div><p>□ 有把握　□ 一般　□ 没把握</p></section>`).join('');
  document.body.appendChild(box);window.print();box.remove();
}
function growthChart(l){
  const missed=l.people.filter(s=>s.original<s.total);
  const total=missed.length;
  return `<h2>${esc(l.point)}</h2>
    <div class="growthChart">${stages.map((label,i)=>{
      const r=matched(l,i);
      const late=total-r.affected,wrong=r.affected-r.corrected;
      return `<div><span>${label}</span><div class="track" aria-hidden="true"><i style="width:${pctWidth(r.corrected,total)}%"></i><i style="width:${pctWidth(wrong,total)}%"></i></div>
        <strong>${r.corrected} 人答对<small>${wrong} 人答错 · ${late} 人未交</small></strong></div>`;
    }).join('')}</div>
    <p class="cohort">跟踪原来在此考点出错的同一批 ${total} 人。各轮题目不同，未交包含未到复测时间的同学。</p>
    <button class="glass" onclick="refreshProject()">更新投屏数据</button>`;
}
function pctWidth(n,total){return total?n*100/total:0}
function project(index,reveal=false){
  const l=lesson,c=index<=3?l.cards[index-1]:null;
  const body=index===0?`<h1>${esc(l.point)}</h1><p>${esc(l.guide)}</p>`:c?
    `<h2>${esc(c.q)}</h2>${reveal?`<p>参考答案　${esc(c.a)}</p>`:'<button class="glass" onclick="project('+index+',true)">揭晓答案</button>'}`:
    growthChart(l);
  const stage=$('projector')||document.createElement('div');stage.id='projector';
  stage.position={chart:index,reveal};
  stage.innerHTML=`<div class="row">${icon('seed')} 知芽　·　匿名讲评${l.title.startsWith("【模拟】")?"　/　模拟数据":""}<div class="spacer"></div><button class="glass" onclick="endProject()">退出投屏</button></div>
    <section><small>0${index+1}　/　05　　 ${['讲评要点',...levels.slice(0,3),'同组纠错追踪'][index]}</small>${body}</section>
    <div class="row"><button class="glass" onclick="project(${index-1})" ${!index?'disabled':''}>上一页</button>
      <div class="spacer"></div><button class="btn" onclick="project(${index+1})" ${index===4?'disabled':''}>下一页 ${icon('arrow')}</button></div>`;
  if(!stage.isConnected)document.body.appendChild(stage);
}
document.addEventListener('keydown',e=>{
  if(!$('projector')||!['ArrowLeft','ArrowRight'].includes(e.key))return;
  e.preventDefault();
  const buttons=$('projector').lastElementChild.querySelectorAll('button');
  buttons[e.key==='ArrowLeft'?0:1].click();
});
function endProject(){$('projector')?.remove()}
async function refreshProject(){
  try{const l=await api('/api/lesson/'+lesson.id);if($('projector')){lesson=l;project(4)}}catch(e){toast(e.message)}
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')endProject()});

async function loadGrowth(){
  const session=S,id=S.growthRequest=(S.growthRequest||0)+1;
  S.growthError=false;
  if(!S.growth&&S.stab==='growth')render();
  try{
    const j=await api('/api/growth');
    if(session!==S||id!==S.growthRequest)return;
    S.growth=j.tasks;S.personal=j.personal;
  }catch(e){
    if(session!==S||id!==S.growthRequest)return;
    S.growthError=true;toast(e.message);
  }
  if(S.stab==='growth')render();
}

function personalSummary(){
  const p=S.personal;
  if(!p)return '';
  const n=p.cards.length,first=p.cards[0];
  const title=n?(first.mistakes?'错题重练':'温故练习'):p.done?'今天的自主复习已完成':'自主复习';
  const detail=n?`${esc(first.point)} · ${esc(first.task)} · 第 ${esc(first.no)} 题`:
    p.due?'下次复习　'+esc(p.due):studyNotice(p)||'提交作业后，这里会按批改结果安排复习。';
  return `<div class="selfLead"><div class="row">
    <span class="tag green">${icon('seed')} 自主复习</span>
    ${n||p.done?`<span class="muted">今日已练 ${p.done} / ${n+p.done} 题</span>`:''}
    <div class="spacer"></div><button class="quietLink" onclick="loadGrowth()">${icon('refresh')}刷新</button>
    </div>
    <h3>${title}</h3><div class="selfTopic">${detail}</div>
    <div class="row">${n?`<button class="btn red" onclick="startSelfReview()">${p.done?'继续复习':'开始复习'}${icon('arrow')}</button>`:''}
      ${p.confirmed?`<button class="btn" onclick="setStab('wrong')">我的错题本</button>`:
        `<button class="btn" onclick="setStab('work')">查看作业</button>`}
    </div></div>`;
}
function startSelfReview(){
  const q=S.personal?.cards[0];
  if(!q)return;
  const src=q.photo?'/uploads/'+encodeURIComponent(q.photo):'';
  panel(q.point,`<div class="solo" data-item="${q.id}">
    <div class="muted">${esc(q.task)}${q.attempts>1?' · 第 '+q.attempt+' 次提交':''} · 第 ${esc(q.no)} 题</div>
    ${q.stem?`<p class="selfStem">${fmtOpts(q.stem)}</p>`:''}
    ${src?`<button type="button" class="quietLink" data-src="${esc(src)}" onclick="viewPhoto(this.dataset.src)">${icon('photo')}查看原卷</button>`:''}
    ${!q.stem&&src?`<img class="auditPic clickable" decoding="async" alt="原卷预览" data-sheet="${esc(src)}" onclick="viewPhoto(this.dataset.sheet)">`:''}
    ${!q.stem?'<div>请对照原作业，独立重做这道题。</div>':''}
    <textarea aria-label="本次作答" placeholder="写下答案，或在纸上作答" rows="2" maxlength="1200"></textarea>
    <div class="selfResult"><button class="btn red" onclick="checkSelfReview(this)">核对答案</button></div>
    </div>`,'selfReview');
}

async function checkSelfReview(button,remembered){
  const session=S,box=button.closest('.solo'),result=box.querySelector('.selfResult');
  if(box.busy)return;
  box.busy=true;
  try{
    const response=await postJSON('/api/review/'+box.dataset.item,{day:S.personal.day,remembered});
    if(session!==S)return;
    if(remembered===undefined){
      if(!box.isConnected)return;
      result.innerHTML=`<div class="advice"><b>参考答案</b><p>${esc(response.reference)||'请结合老师的批注核对。'}</p>
        ${response.analysis?nl(response.analysis):''}</div><div class="muted">自评只调整复习时间，不改变成绩。</div>
        <div class="row"><button class="btn" onclick="checkSelfReview(this,false)">明天再练</button>
          <button class="btn red" onclick="checkSelfReview(this,true)">会了，三天后复习</button></div>`;
      result.scrollIntoView({block:'nearest'});
      return;
    }
    S.personal=response.personal;
    if($('personalPlan'))$('personalPlan').innerHTML=personalSummary();
    if(box.isConnected)closeModal();
    toast('已安排在 '+response.due+' 复习');
  }catch(e){
    if(session!==S)return;
    toast(e.message);
    if(e.status===409&&box.isConnected){closeModal();loadGrowth()}
  }finally{box.busy=false}
}

function growthView(){
  const rows=S.growth||[];
  if(!S.growth)return `<div class="wrap slim">${studentTabs()}<div class="card empty">${S.growthError?
    '<p>成长计划读取失败</p><button class="btn sm" onclick="loadGrowth()">重试</button>':'正在读取成长计划…'}</div></div>`;
  const count=rows.filter(r=>r.q).length;
  return `<div class="wrap slim">${studentTabs()}
    ${S.growthError?'<div class="msg warn">更新失败，当前显示上次的记录。<button class="btn sm" onclick="loadGrowth()">重试</button></div>':''}
    <section id="personalPlan">${personalSummary()}</section>
    <div class="classPracticeHead"><h3>老师布置的练习</h3>${count?`<b>今日待做 ${count} 题</b>`:''}</div>
    ${rows.map(r=>`<div class="card"><div class="row"><h3>${esc(r.point)}</h3><span class="tag green">${r.pending?(stages[r.step]||(r.delayed?'延时验证':'课前回练')):esc(r.signal)}</span></div>
      <p class="muted">${esc(r.title)} · ${levels[r.level]}</p>
      <div>${trail(r.history)}</div>
      ${r.q?`<p><b>${esc(r.q)}</b></p><form class="growthForm" data-round="${r.lesson}-${r.step}" onsubmit="answerGrowth(event,${r.lesson},${r.step})">
      <input type="text" required maxlength="100" name="answer" placeholder="填写简短答案" aria-label="作答">
      <select name="confidence" required aria-label="把握程度"><option value="">有多大把握？</option><option value="sure">有把握</option><option value="normal">一般</option><option value="guess">没把握</option></select>
      <button class="btn red">提交本轮答案</button></form>`:r.pending?`<p>下次复习　${esc(r.due)}</p>`:`<p>${esc(r.guide||'')}</p><p>${r.history.at(-1)?.correct?'试着向同学解释你的方法。':'对照方法订正，留意老师安排的回练。'}</p>`}</div>`).join('')||'<div class="card muted">暂时没有分配给你的课堂练习。老师开课后，分配的练习会显示在这里。</div>'}</div>`;
}
async function answerGrowth(e,id,step){
  e.preventDefault();const f=e.target;if(f.busy)return;f.busy=true;
  try{
    const j=await postJSON('/api/growth/'+id,{step,answer:f.elements.answer.value,confidence:f.elements.confidence.value});
    if(!f.isConnected)return;
    panel(j.correct?'本轮答对了':'请对照答案再想一想',`<p>参考答案　${esc(j.answer)}</p>
    <p>${esc(j.tip||'')}</p>${j.due?`<b>下次复习　${j.due}</b>`:''}<p>短答案按文字或数学等价判定。如有疑问，请老师核对。</p>`);
    loadGrowth();
  }catch(err){toast(err.message)}finally{f.busy=false}
}
async function chooseRoom(room,subject=S.state.view.subject){
  if(S.switching||room===S.state.view.room&&subject===S.state.view.subject)return;
  S.switching=true;
  try{
    await postJSON('/api/room',{room,subject});
    clearTimeout(window._verT);lesson=null;clearPhotos();releaseBatch();
    const draws=S.draws;
    S=freshState();S.draws=draws;await boot();
    if(S.role)toast('已切换到'+S.state.view.roomName+' · '+(S.state.view.subject||'全科'));
  }catch(e){toast(e.message);render()}finally{S.switching=false}
}
function manageTeachers(){
  panel('学科教师',`<p class="advice">学科教师仅能管理任教学科。</p>
    ${S.state.view.teachers.map(t=>`<div class="lessonRow staffRow"><b>${esc(t.name)}</b><span>${esc(t.username)}</span><span class="tag green">${esc(t.teaches)}</span></div>`).join('')}
    <details><summary>添加学科教师</summary>
    <form id="newStaff">${[['name','姓名'],['username','登录账号'],['subject','任教学科 · 与作业学科一致'],['password','初始密码 · 至少 10 位']].map(([k,label])=>`<label class="f"><span>${label}</span><input name="${k}" autocomplete="off" type="${k==='password'?'password':'text'}" required></label>`).join('')}
    <button class="btn red">创建账号</button></form></details>`,'teachers');
  $('newStaff').onsubmit=async e=>{
    e.preventDefault();
    try{await postJSON('/api/teachers',Object.fromEntries(new FormData(e.target)));await refreshState();manageTeachers();toast('已创建')}
    catch(err){toast(err.message)}
  };
}

let draw=null;
function openLottery(){
  const submitted=new Set(S.state.subs.map(s=>s.no));
  const people=S.state.students.map(s=>({...s,submitted:submitted.has(s.username)}));
  const key=S.state.view?.room||1;
  S.draws ||= {};
  const record=S.draws[key] ||= {history:[],absent:new Set()};
  draw={people,record,mode:'all',size:1,winners:[],rolling:false};
  const board=document.createElement('div');board.id='rollBoard';
  document.body.appendChild(board);renderBoard();
}
function closeLottery(){
  if(!draw)return;
  clearTimeout(draw.timer);
  if(document.fullscreenElement===$('rollBoard'))document.exitFullscreen().catch(()=>{});
  $('rollBoard')?.remove();draw=null;
}
function randomIndex(n){
  const bucket=new Uint32Array(1),limit=Math.floor(4294967296/n)*n;
  do{crypto.getRandomValues(bucket)}while(bucket[0]>=limit);
  return bucket[0]%n;
}
function drawPool(){
  const {people,record,mode}=draw;
  const picked=new Set(record.history.flat().map(s=>s.uid));
  return people.filter(s=>!record.absent.has(s.uid)&&!picked.has(s.uid)&&(mode==='all'||(mode==='submitted')===s.submitted));
}
function takeRandom(pool,n){
  const result=[];
  while(pool.length&&n--)result.push(pool.splice(randomIndex(pool.length),1)[0]);
  return result;
}
function boardSetting(k,v){
  if(draw.rolling)return;
  draw.winners=[];
  if(k==='absent'){
    const a=draw.record.absent;
    if(a.has(v))a.delete(v);else a.add(v);
  }else if(k==='reset'){draw.record.history=[]}
  else draw[k]=v;
  renderBoard();
}
function renderBoard(){
  const {people,record,mode,size,winners,rolling}=draw, pool=drawPool();
  const selected=new Set(record.history.flat().map(s=>s.uid)), remaining=new Set(pool.map(s=>s.uid));
  const label=s=>esc(s.name)+(people.some(p=>s.name===p.name&&p.uid!==s.uid)?' · '+esc(s.username):'');
  const blocked=rolling?'disabled':'';
  const board=$('rollBoard');
  board.innerHTML=`<div class="boardIn">
    <header class="rollHead"><span class="rollMark">${icon('seed')}</span><b>知芽 · 课堂点名</b><span class="roomLabel">${esc(S.state.view?.roomName||'我的班级')}</span><div class="spacer"></div>
      ${document.fullscreenEnabled?'<button onclick="boardScreen()">全屏</button>':''}<button onclick="closeLottery()">退出</button></header>
    <div class="rollLine"><div class="rollModes">${[['all','全班'],['submitted','已交'],['missing','未交']].map(([k,title])=>`<button ${blocked} aria-pressed="${mode===k}" onclick="boardSetting('mode','${k}')">${title}</button>`).join('')}</div>
      <span>候选 <b>${pool.length}</b> / ${people.length}</span><div class="spacer"></div>
      <button ${blocked} onclick="boardSetting('reset')">重置轮次</button></div>
    <div class="rollHero">
      <div id="rollCaption">${rolling?'正在抽取':winners.length?'请上场 · 第 '+record.history.length+' 轮':pool.length?'准备好了吗？':!people.length?'请先添加学生':mode==='missing'&&people.every(s=>s.submitted)?'已全部提交':'当前范围没有剩余候选人'}</div>
      <div id="rollNames" class="${winners.length?'landed':''}" aria-live="${rolling?'off':'polite'}">${winners.length?winners.map(s=>`<span>${label(s)}</span>`).join(''):rolling?'···':pool.length?'今天，谁来分享？':'—'}</div>
      <div class="rollAction"><div class="rollModes">${[1,2,3].map(n=>`<button ${blocked} aria-pressed="${size===n}" onclick="boardSetting('size',${n})">${n} 人</button>`).join('')}</div>
        <button id="rollGo" onclick="toggleRolling()" ${!pool.length?'disabled':''}>${rolling?'停！':pool.length&&pool.length<size?'抽取剩余 '+pool.length+' 人':winners.length?'再抽一轮':'开始点名'} <kbd>空格</kbd></button></div>
    </div>
    <div class="rollLine"><b>班级名单</b><span>点姓名标记缺席 · 已抽不重复</span><div class="spacer"></div><span>已抽 ${selected.size}　缺席 ${record.absent.size}</span></div>
    <div class="rollTiles">${people.map(s=>`<button id="tile${s.uid}" ${blocked} class="${winners.includes(s)?'winner':selected.has(s.uid)?'picked':record.absent.has(s.uid)?'absent':!remaining.has(s.uid)?'outside':''}" onclick="boardSetting('absent',${s.uid})">${label(s)}</button>`).join('')}</div>
    <div class="rollHistory"><b>本节记录</b>${record.history.slice().reverse().map((list,i)=>`<span>${record.history.length-i}　${list.map(label).join('、')}</span>`).join('')||'点名结果会显示在这里'}</div>
  </div>`;
}
async function boardScreen(){
  try{if(document.fullscreenElement)await document.exitFullscreen();else await $('rollBoard').requestFullscreen()}
  catch{toast('可用浏览器的全屏模式')}
}
function toggleRolling(){
  if(!draw)return;
  if(draw.rolling){
    clearTimeout(draw.timer);
    draw.winners=takeRandom(drawPool(),draw.size);
    draw.record.history.push(draw.winners);
    draw.rolling=false;renderBoard();return;
  }
  if(!drawPool().length)return;
  draw.winners=[];draw.rolling=true;renderBoard();
  const slow=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const pool=drawPool();
  function tick(){
    if(!draw?.rolling)return;
    const group=takeRandom([...pool],draw.size);
    $('rollNames').innerHTML=group.map(s=>`<span>${esc(s.name)}</span>`).join('');
    document.querySelectorAll('.rollTiles .lit').forEach(el=>el.classList.remove('lit'));
    group.forEach(s=>$('tile'+s.uid).classList.add('lit'));
    draw.timer=setTimeout(tick,slow?460:105);
  }
  tick();
}
document.addEventListener('keydown',e=>{
  if(!draw)return;
  if(e.key==='Escape')closeLottery();
  else if(e.code==='Space'){e.preventDefault();if(!e.repeat)toggleRolling()}
});
