/* 复习与授课进度。页面刷新时重新读取教师当前班级、学科的记录。 */
const signalNames={sure:'有把握',normal:'一般',guess:'没把握'};
function recallHome(){
  if(!S.recalls){
    if(!S.readingRecalls)setTimeout(readRecalls,0);
    return '<div class="card empty">正在整理授课与复测记录…</div>';
  }
  const d=S.recalls, rows=d.lessons;
  const focus=rows.filter(l=>l.eligible).sort((x,y)=>y.relapse-x.relapse||y.eligible-x.eligible)[0];
  const due=rows.filter(l=>l.due).sort((x,y)=>y.due-x.due)[0];
  const next=focus||due||rows.filter(l=>!l.taught).sort((x,y)=>x.planned.localeCompare(y.planned))[0];
  const total=k=>rows.reduce((n,l)=>n+l[k],0);
  const byStudent=new Map();
  for(const l of rows)for(const p of l.people){
    if(!byStudent.has(p.uid))byStudent.set(p.uid,p);
  }
  const en=rows.filter(l=>l.taught).length;
  return `<section class="recallCover">
    <div><div class="field-label"><i></i>抗遗忘追踪　${d.today}</div>
    <h2>${focus?'下一课的前 3 分钟':due?'今天先收哪些练习？':next?'下一节待讲的课':'授课与掌握进度'}</h2>
    <p>${next?esc(next.subject)+' · '+esc(next.point)+'　':''}${focus?focus.eligible+' 人完成三轮后仍需回练。换个情境再问一次，检验能否独立答对。':due?due.due+' 人到期未交。缺交单独记录，不计作答错。':next?'计划 '+esc(next.planned)+' 授课。开课后学生才能看到练习。':'从讲评台选择一个考点，先备课，再开课。'}</p>
    <button class="btn" onclick="${next?(focus?'warmupEditor('+focus.id+')':'openLesson('+next.id+')'):"setTab('studio')"}">${focus?'安排课前回练':due?'登记与核对':next?'查看备课':'去备课'} ${icon('arrow')}</button></div>
    <div class="recallCount"><strong>${en}<small> / ${rows.length}</small></strong>已开课 · 讲评课</div></section>
    ${kpis([['到期未交',total('due'),'人次'],['由对转错',total('relapse'),'人次'],['待安排回练',total('eligible'),'人次'],['三轮已交',total('done'),'人次']])}
    <section class="card"><div class="row"><h3>教学进度</h3><div class="spacer"></div>
    <button class="btn sm" onclick="readRecalls()">刷新</button></div>
    <p class="muted">统计当前班级和所选学科的全部讲评课。每人每课算 1 人次，各项可能重叠。由对转错指最近两轮先对后错，仅提示回看。</p>
    <div class="recallFilters"><select aria-label="学习轨迹" id="pupilFilter" onchange="drawLedger()"><option value="">全班 · 授课进度</option>
      ${Array.from(byStudent.values()).map(p=>`<option value="${p.uid}">${esc(p.name)} · ${esc(p.no)}</option>`).join('')}</select>
    <select id="lessonFilter" aria-label="筛选跟进状态" onchange="drawLedger()"><option value="">全部状态</option><option value="plan">已备课</option><option value="due">到期未交</option><option value="relapse">由对转错</option><option value="eligible">待安排回练</option></select></div>
    <div id="ledger">${ledger(rows,d.today)}</div></section>`;
}
async function readRecalls(){
  const session=S;if(S.readingRecalls||S.tab!=='recall')return;
  S.readingRecalls=true;
  try{const data=await api('/api/retention');
    if(S!==session)return;
    S.recalls=data;
    if(S.tab==='recall'&&$('deskView'))$('deskView').innerHTML=recallHome();
  }catch(e){if(S===session&&S.tab==='recall'&&$('deskView'))$('deskView').innerHTML='<div class="card"><button class="btn" onclick="readRecalls()">重试</button></div>';toast(e.message)}
  finally{session.readingRecalls=false}
}
function drawLedger(){
  $('ledger').innerHTML=ledger(S.recalls.lessons,S.recalls.today,Number($('pupilFilter').value),$('lessonFilter').value);
}
function trail(hist){
  return hist.map((h,i)=>`<span class="trace ${h.correct?'hit':'miss'}" title="${esc(h.at)} ${signalNames[h.confidence]||''}">${h.delayed?'验证':i>2?'回练':i===0?'当堂':'复'+i} ${h.correct?'✓':'×'}</span>`).join('');
}
function ledger(rows,today,uid=0,filter=''){
  return rows.map(l=>{
    const p=uid?l.people.find(s=>s.uid===uid):null;
    if(uid&&!p)return '';
    const n=l.people.length;
    const due=p?!!p.due&&p.due<=today:l.due;
    const when=p?p.due:l.people.map(s=>s.due).filter(Boolean).sort()[0];
    if(filter&&!(filter==='plan'?!l.taught:filter==='due'?due:(p||l)[filter]))return '';
    const phase=!l.taught?'已备课':l.eligible?'待回练':l.open_count?'跟进中':'已完成';
    return `<button class="courseLine" onclick="openLesson(${l.id},false,'${l.taught?'follow':'course'}')">
      <span><small>${esc(l.subject)}　${l.taught?'已讲 '+l.taught.slice(0,10):'计划 '+l.planned}</small>
      <b>${esc(l.point)}</b><small>${esc(l.title)}</small></span>
      <span>${p?`原答对 ${p.original}/${p.total}<div>${trail(p.history)}</div>`:`<small>当堂 ${l.started}/${n}　 三轮完成 ${l.done}/${n}</small>
        <progress value="${l.done}" max="${n||1}"></progress><small>由对转错 ${l.relapse} 人　待回练 ${l.eligible} 人</small>`}</span>
      <span><b>${p&&l.taught?esc(p.signal):phase} ›</b><small>${due?(p?'到期未交':l.due+' 人到期未交'):when?'下次 '+when:''}</small></span></button>`;
  }).join('')||'<div class="empty">当前筛选下还没有讲评记录</div>';
}
function lessonUrl(id,extra=''){return '/api/lesson/'+id+extra}
function slideTools(l,w=0){
  const mode=w?'?warmup='+w:'';
  return `<div class="row deckActions"><button class="btn red" onclick="showDeck(${l.id},${w})">${w?'回练投屏':'课件预览与投屏'}</button>
    <a class="btn" href="${lessonUrl(l.id,'/slides.pptx'+mode)}" download>下载${w?'回练':'授课'} PPT</a></div>`;
}
function lessonHeader(l){
  return `<section class="lessonLead"><div class="row"><strong>${l.taught?'已开课 · '+esc(l.taught):'备课完成 · 计划 '+esc(l.planned)}</strong>
    ${!l.taught?`<button class="btn red" onclick="startLesson(${l.id})">开课并发当堂练习</button>`:''}</div>
    <p>${l.taught?'先讲例题，再收练习。纸笔与在线记录可以混用。':'学生暂时看不到练习。确认开课后，按每人实际作答日期安排复测。'}</p>
    ${slideTools(l)}
    <small>可编辑 .pptx，含授课备注。复测题和花名册不进入课件。${l.adaptive?'新课按实际作答动态排期。':'原有课程保留既定复测间隔。'}</small>
    ${l.opener?`<div class="starter"><b>把上一课带进来 · ${esc(l.opener.point)}</b><p>同学科有到期回练。将它插到封面后，作为本节课的前 3 分钟。</p>
      <div class="row"><button class="btn sm" onclick="showDeck(${l.id},0,true)">合并预览</button><a class="btn sm" href="/api/lesson/${l.id}/slides.pptx?include=true" download>下载含回练的 PPT</a></div></div>`:''}
    </section>`;
}
async function startLesson(id){
  if(!confirm('现在开始授课并向分组学生开放当堂练习？'))return;
  try{await postJSON(lessonUrl(id,'/start'),{});updateLessons(id,'paper')}catch(e){toast(e.message)}
}
function updateLessons(id,page='course'){
  mentor.refresh();
  openLesson(id,false,page);S.recalls=null;clearDesk();
  if(S.tab==='recall')readRecalls();else loadDesk()
}
async function showDeck(id,w=0,include=false,page=0){
  const session=S,owner=lesson;
  try{
    const pages=(await api(lessonUrl(id,'/slides?warmup='+w+'&include='+include))).pages;
    if(S!==session||owner!==lesson||!$('mask').classList.contains('on'))return;
    owner.pages=pages;owner.deck={w,include};presentPage(pages[page]?page:0);
  }catch(e){toast(e.message)}
}
function presentPage(i){
  const pages=lesson.pages,p=pages[i],stage=$('projector')||document.createElement('div');
  stage.id='projector';
  stage.position={...lesson.deck,page:i};
  stage.innerHTML=`<div class="row">${icon('seed')} 知芽　${p.demo?'模拟课堂':''}<div class="spacer"></div><button class="glass" onclick="endProject()">退出投屏</button></div>
    <section><small>${i+1} / ${pages.length}　 ${esc(p.title)}</small>${p.question?`<p>${esc(p.question)}</p>`:''}<h2 class="${p.body.length>52?'longSlide':''}">${esc(p.body)}</h2>${p.bars?mentor.chart(p.bars):''}<p>${esc(p.cue)}</p></section>
    <div class="row"><button class="glass" onclick="presentPage(${i-1})" ${!i?'disabled':''}>上一页</button><div class="spacer"></div><button class="btn" onclick="presentPage(${i+1})" ${i===pages.length-1?'disabled':''}>下一页 ${icon('arrow')}</button></div>`;
  if(!stage.isConnected)document.body.appendChild(stage);
}
function recovery(l){
  const eligible=l.people.filter(p=>p.eligible);
  const again=l.people.filter(p=>p.relapse);
  const rows=l.people.filter(s=>s.history.length).sort((a,b)=>Number(b.eligible)-Number(a.eligible)||Number(b.relapse)-Number(a.relapse));
  if(!l.taught)return '';
  return `<section class="recovery"><h3>抗遗忘追踪</h3>
    <p>最近两轮由对转错 ${again.length} 人，完成三轮后待回练 ${eligible.length} 人。题目难度会变，建议结合原卷核对。</p>
    ${eligible.length?`<button class="btn red" onclick="warmupEditor(${l.id})">为 ${eligible.length} 人安排课前 3 分钟</button>`:''}
    ${l.warmups.filter(w=>!w.parent).reverse().map(w=>`<div class="starter"><b>${w.due} 回练 · 已交 ${w.done}/${w.n}</b>
      <p>本轮答对 ${w.hits} 人。已交者中，上一轮答错 ${w.previous} 人，其中 ${w.changed} 人这次改对。</p>
      <details><summary>查看题目和解法</summary><p>${esc(w.q)}</p><p>${esc(w.a)}　${esc(w.tip)}</p></details>${slideTools(l,w.id)}${delayedResults(l,w)}</div>`).join('')}
    <details><summary>逐人查看作答轨迹和建议</summary>
    ${rows.map(p=>`<div class="pathRow"><b>${esc(p.name)} · ${esc(p.no)}</b> ${esc(p.signal)}<div>${trail(p.history)}</div>
      <small>${signalAdvice(p)}</small></div>`).join('')||'暂无作答'}</details></section>`;
}
function delayedResults(l,w){
  const v=l.warmups.find(x=>x.parent===w.id);
  if(!v)return '';
  const pairs=l.people.flatMap(p=>p.history.filter(h=>h.warmup===v.id&&p.history[h.step-1].correct));
  return `<div class="starter"><b>延时验证 · 已交 ${v.done}/${v.n}　到期未交 ${v.ready||0}</b>
    <p>在已交验证题的学生中，${pairs.length} 人回练时答对，其中 ${pairs.filter(h=>h.correct).length} 人隔天或更久后仍答对。${v.previous?`回练答错的 ${v.previous} 人中，${v.changed} 人已改对。`:''}</p>
    <details><summary>仅教师可见 · 验证题和解法</summary><p>${esc(v.q)}</p><p>${esc(v.a)}　${esc(v.tip)}</p></details></div>`;
}
function signalAdvice(p){
  if(p.warmup)return (p.delayed?'延时验证 ':'课前回练 ')+p.due;
  return ({自信答错:'请学生解释理由，用反例检查误解。',由对转错:'遮住笔记，让学生回忆上次用过的方法。',连续答错:'先拆成一步，个别核对关键条件。',首轮答错:'先核对第一处偏差。',猜对待验:'换个情境，请学生独立说明理由。',刚刚改对:'下次抽查解题依据。',连续答对:'尝试迁移到新情境。'})[p.signal]||'按计划复测。';
}
async function warmupEditor(id,auto=false){
  if(paperCount())return toast('请先保存纸笔登记');
  const session=S;
  try{
    const l=await api(lessonUrl(id));
    if(session!==S)return;
    const roster=l.people.filter(s=>s.eligible);
    if(!roster.length){toast('名单有变化，请查看最新进度');return updateLessons(id,'follow')}
    panel('下一课的前 3 分钟',`<h3>${esc(l.point)} · ${roster.length} 人</h3>
      <p>三轮后最近一次答错或没把握但答对的同学会收到回练。其余同学可跟随投屏口头作答。</p>
      <details><summary>核对名单</summary>${roster.map(p=>`<p>${esc(p.name)} · ${esc(p.no)}　${esc(p.signal)}</p>`).join('')}</details>
      <p>90 秒独立作答，收卷后用 60 秒核对，最后 30 秒复述易错点。</p>
      <button class="btn" id="newWarm">换情境出题</button>
      <form id="warmForm"><label class="f">回练日期<input type="date" required name="due" min="${l.today}" value="${l.today}"></label>
      ${[['q','题目',300],['a','唯一短答案',100],['tip','讲解与自检方法',250]].map(([k,label,n])=>`<label class="f">${label}<textarea name="${k}" maxlength="${n}" required></textarea></label>`).join('')}
      <h3>第二题 · 延时验证</h3><p>不会进入投屏或 PPT。回练答对后隔 7 天验证，没把握但答对隔 2 天，答错隔 1 天。</p>
      ${[['q','新情境题目',300],['a','唯一短答案',100],['tip','验证后展示的解法',250]].map(([k,label,n])=>`<label class="f">${label}<textarea name="v${k}" maxlength="${n}" required></textarea></label>`).join('')}
      <div class="row"><button class="btn red">确认并安排回练</button><button class="btn" type="button" onclick="openLesson(${id})">返回</button></div></form>`);
    const f=$('warmForm'),b=$('newWarm');
    b.onclick=async()=>{
      if(f.elements.q.value&&!confirm('替换当前题目？'))return;
      b.disabled=true;b.textContent='正在准备…';
      try{const w=await postJSON(lessonUrl(id,'/warmup'),{draft:true});
        for(const k of ['q','a','tip']){f.elements[k].value=w[k];f.elements['v'+k].value=w.verify[k]}
      }catch(e){toast(e.message)}finally{b.disabled=false;b.textContent='换情境出题'}
    };
    if(auto)b.click();
    f.onsubmit=async e=>{
      e.preventDefault();if(f.busy||b.disabled)return;f.busy=true;
      try{const result=await postJSON(lessonUrl(id,'/warmup'),{...Object.fromEntries(new FormData(f)),verify:Object.fromEntries(['q','a','tip'].map(k=>[k,f.elements['v'+k].value])),uids:roster.map(p=>p.uid)});
        if(session===S){toast('已为 '+result.count+' 人安排回练');updateLessons(id,'follow')}
      }catch(err){toast(err.message)}finally{f.busy=false}
    };
  }catch(e){toast(e.message)}
}
function cardFor(l,p,record){
  const step=record?record.step:p.step;
  if(step>=3)return l.warmups.find(w=>w.id===(record?record.warmup:p.warmup));
  return l.cards[!step?p.level:step+2];
}
