// 教师端只渲染当前登录、班级、学科和作业对应的简报。
const mentor=(()=>{
  let timer,observer;
  const face=()=>`<svg viewBox="0 0 72 72" class="budFace" aria-hidden="true">
    <path fill="#064e3d" opacity=".12" d="M11 60Q36 49 61 60Q36 74 11 60"/>
    <path d="M35 30Q36 19 45 11" fill="none" stroke="#117e52" stroke-width="4" stroke-linecap="round"/>
    <path d="M36 23Q32 4 13 8Q14 26 36 23" fill="#5bc96f"/>
    <path d="M37 20Q38 3 59 3Q58 23 37 20" fill="#1da769"/>
    <path d="M37 21L50 11M34 22L21 13" stroke="#ddf8a2" stroke-width="2.4" stroke-linecap="round"/>
    <path d="M10 44Q10 24 36 22Q62 24 62 44Q63 62 36 63Q9 62 10 44" fill="#b5ebcd" stroke="#047655" stroke-width="2.2"/>
    <ellipse cx="36" cy="41" rx="24.5" ry="18.3" fill="#fffff4"/>
    <path d="M14 40Q35 27 58 38Q52 20 30 24Q19 26 14 40" fill="#e3f9cc"/>
    <g fill="#145342"><ellipse cx="26" cy="42" rx="3" ry="4.4"/><ellipse cx="46" cy="42" rx="3" ry="4.4"/></g>
    <g fill="#fff"><circle cx="25" cy="40" r="1.2"/><circle cx="45" cy="40" r="1.2"/></g>
    <g fill="#ffbc9c"><ellipse cx="19" cy="48" rx="4" ry="2"/><ellipse cx="53" cy="48" rx="4" ry="2"/></g>
    <path d="M32 48Q36 53 40 48" stroke="#145342" stroke-width="2.5" fill="none" stroke-linecap="round"/>
    <path fill="#ffb544" d="M59 22l2 5 5 2-5 2-2 5-2-5-5-2 5-2z"/></svg>`;
  const current=()=>S.brief?.tid===S.tid?S.brief:null;
  const path=()=>'/api/mentor/'+S.tid;
  const inPanel=()=>$('modal')?.dataset.kind==='mentor';
  const valid=r=>r?.points.some(p=>p.wrong);
  const ready=r=>r?.deck.state==='ready';
  const working=r=>r?.deck.state==='working';
  const chart=rows=>`<div class="budChart">${rows.map(p=>`<div><b>${esc(p.name)}</b>
    <span><i style="width:${100*p.n/p.total}%"></i></span><strong>${p.n} / ${p.total} 人</strong></div>`).join('')}</div>`;
  function pin(){
    const slot=document.querySelector('.tutorSlot'), el=$('tutor');
    if(!slot||!el||el.classList.contains('dragged'))return;
    const r=slot.getBoundingClientRect();
    el.style.setProperty('--bud-x',r.left+'px');
    el.style.setProperty('--bud-y',r.top+'px');
  }
  function mount(){
    const slot=document.querySelector('.tutorSlot');
    if(!slot)return;
    if(window.ResizeObserver){
      observer??=new ResizeObserver(pin);
      observer.disconnect();observer.observe(slot);observer.observe(slot.parentNode);
    }
    pin();requestAnimationFrame(pin);
    if(!current()||Date.now()-(S.briefAt||0)>25000)refresh();
  }
  function reset(){
    $('tutor').classList.remove('dragged');
    for(const k of ['top','left','right','bottom','--tutor-top'])$('tutor').style.removeProperty(k);
    try{localStorage.removeItem('zhiya-tutor-pos-v2')}catch{}
    pin();
  }
  function stateKey(r){
    return JSON.stringify([r.fingerprint,r.today,r.final,r.waiting,r.deck,r.auto,r.due,r.priority,r.lessons,r.people]);
  }
  function updateHero(){
    const el=$('mentorHero');
    if(el){
      el.innerHTML=hero();
      el.nextElementSibling.hidden=!!el.innerHTML;
    }
  }
  function later(){
    clearTimeout(timer);
    timer=setTimeout(()=>refresh(),working(current())?1800:45000);
  }
  async function refresh(){
    if(!S||S.role!=='teacher'||!S.tid)return;
    if(document.hidden&&!inPanel()){later();return}
    if(S.requestBrief?.tid===S.tid)return S.requestBrief.promise;
    const owner=S,tid=S.tid,previous=current();
    const job={tid};
    S.requestBrief=job;
    job.promise=(async()=>{
      try{
        const r=await api(path());
        if(owner!==S||S.tid!==tid||S.requestBrief!==job||S.makingBrief===tid)return;
        const changed=!previous||stateKey(previous)!==stateKey(r);
        S.briefAt=Date.now();
        if(!changed)return;
        S.brief=r;
        updateHero();
        $('tutor').classList.toggle('unread',!inPanel()&&!!(r.priority||r.due||valid(r)||r.waiting||ready(r)));
        $('tutor').title='小萌芽 · '+r.headline;
        if(inPanel()){
          const query=$('budFind')?.value,group=$('budGroup')?.value;
          paint();
          if($('budFind')&&query!==undefined){$('budFind').value=query;$('budGroup').value=group;filter()}
        }
        if(ready(r)&&previous&&!ready(previous)){
          toast('整课已备好，可预览或下载 PPT');
          clearDesk();loadDesk();
        }else if(previous&&!inPanel()&&!$('mask').classList.contains('on')&&!$('projector')&&!draw){
          if(previous.final!==r.final)toast('小萌芽更新了简报 · 已定稿 '+r.final+' 人');
          else if(previous.due!==r.due)toast('小萌芽更新了复测进度 · 到期未交 '+r.due+' 项');
        }
      }catch(e){
        if(owner===S&&inPanel()&&!current())$('briefBody').innerHTML='<button class="btn" onclick="mentor.refresh()">重新读取简报</button>';
      }finally{
        if(owner===S&&S.requestBrief===job){S.requestBrief=null;later()}
      }
    })();
    return job.promise;
  }
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-(S.briefAt||0)>15000)refresh()});
  function cta(r){
    if(ready(r))return `<button class="btn red" onclick="openLesson(${r.deck.id})">${r.deck.taught?'查看授课进度':'预览整课'} ${icon('arrow')}</button>`;
    if(working(r))return '<button class="btn red" disabled>正在生成整课…</button>';
    if(valid(r))return `<button class="btn red" onclick="mentor.prepare()">${icon('screen')} ${r.deck.state==='failed'||r.auto==='failed'?'重新生成 PPT':'生成整课 PPT'}</button>`;
    return `<button class="btn red" onclick="closeModal();goDesk('${r.waiting?'todo':'all'}')">${r.waiting?'处理待核作业':'查看提交'}</button>`;
  }
  function hero(){
    const r=current();
    if(!r||!r.total||!r.final&&!r.waiting&&!r.auto)return '';
    const title=ready(r)?r.deck.taught?'跟进「'+r.points[0].point+'」的掌握情况':'「'+r.points[0].point+'」整课已备好':r.headline;
    return `<section class="nextAction budHero">${bookArt()}<div class="focusText">
      <button class="budBy" onclick="mentor.open()">${face()}小萌芽 · 教学简报 <span>${r.final}/${r.total} 人定稿</span></button>
      <h2>${esc(title)}</h2><p>${esc(r.why)}</p>
      <div class="row">${cta(r)}<button class="glass" onclick="mentor.open()">查看全班分析</button></div>
      </div></section>
      ${r.due||r.priority?`<button class="budAlert" onclick="mentor.open('follow')"><i></i>${r.duePeople} 人有到期练习 · ${r.priority} 人建议关注 <b>查看跟进 ${icon('arrow')}</b></button>`:''}`;
  }
  function open(page='brief'){
    if(!S.tid){toast('创建作业后就可以查看班级简报');openTutor();return}
    if(!['brief','follow','class'].includes(page))page='brief';
    S.briefPage=page;
    $('tutor').classList.remove('unread');
    panel('小萌芽',`<div class="budTabs">${[['brief','学情简报'],['follow','复测跟进'],['class','全班掌握情况']].map(([key,title])=>`<button data-part="${key}" onclick="mentor.page('${key}')">${title}</button>`).join('')}</div>
      <section id="briefBody" aria-live="polite"></section>
      <div class="budChat"><button class="quietLink" onclick="openTutor()">继续问小萌芽 ${icon('arrow')}</button>
      ${$('tutor').classList.contains('dragged')?'<button class="quietLink" onclick="mentor.reset();this.remove()">图标归位</button>':''}
      <button class="quietLink" onclick="mentor.refresh()">${icon('refresh')} 更新简报</button></div>`,'mentor');
    paint();return refresh();
  }
  function page(key){S.briefPage=key;paint();$('mask').scrollTop=0}
  function paint(){
    if(!inPanel()||!$('briefBody'))return;
    const r=current();
    for(const b of document.querySelectorAll('.budTabs button'))b.setAttribute('aria-pressed',String(b.dataset.part===S.briefPage));
    if(!r){$('briefBody').innerHTML='<div class="empty">正在核对作业和复测记录…</div>';return}
    $('briefBody').innerHTML=`<div class="budSource">${esc(S.state.view.roomName)}　/　${esc(r.title)}　·　${r.today}</div>`+
      (S.briefPage==='follow'?follow(r):S.briefPage==='class'?roster(r):brief(r));
  }
  function metrics(entries){
    return `<div class="budMetrics">${entries.map(([label,n])=>`<div><span>${label}</span><b>${n}</b></div>`).join('')}</div>`;
  }
  function brief(r){
    const rows=r.points.filter(p=>p.wrong).slice(0,5);
    const trend=rows[0]?.trend;
    const how=ready(r)?'课件已保存至「备课与授课」。'+(r.deck.taught?'已开课，可登记纸笔结果。':'确认开课后才给学生发题。'):
      working(r)?'正在整理例题、讲解和五道练习。可以关闭窗口，完成后我会通知你。':
      r.deck.state==='failed'||r.auto==='failed'?'暂时未能生成完整题组。可以重试，已有的讲评课不受影响。':
      '自动选出最多三个共性难点，主考点配三道分层练习和两次复测。复测题不会放入课件。';
    return `<div class="budIntro">${face()}<div><h3>${esc(r.headline)}</h3><p>${esc(r.why)}</p></div></div>
      ${metrics([['定稿 / 全班',r.final+' / '+r.total],['平均分',r.average??'—'],['待处理',r.waiting],['未提交',r.missing]])}
      <div class="budPrepare"><div class="row">${cta(r)}
      ${ready(r)?`<a class="btn" href="/api/lesson/${r.deck.id}/slides.pptx" download>下载 PPT</a>`:''}
      ${r.waiting&&valid(r)?'<button class="quietLink" onclick="closeModal();goDesk(\'todo\')">查看待处理</button>':''}</div>
      <p>${how}</p>
      ${!ready(r)&&!working(r)&&(r.final<r.total||r.auto==='armed')?`<label><input type="checkbox" onchange="mentor.auto(this)" ${r.auto==='armed'?'checked':''}> 本次作业收齐并定稿后自动备课一次</label>`:''}</div>
      ${rows.length?`<div class="budTitle"><h3>哪些知识点需要回讲？</h3><span>出错人数 / 作答人数</span></div>
      ${chart(rows.map(p=>({name:p.point,n:p.affected,total:p.asked})))}
      ${trend?`<div class="budTrend"><b>${esc(rows[0].point)} · 同一批 ${trend.n} 人</b>
        <p>上次有 ${trend.before} 人出错，本次有 ${trend.now} 人出错。其中 ${trend.improved} 人从出错变为全对，${trend.slipped} 人从全对变为出错。</p>
        <small>对照最近一次同考点作业。题目难度可能不同，建议再用新题验证。</small></div>`:''}
      ${rows.map(p=>`<details class="budEvidence"><summary>${esc(p.point)} · 错 ${p.wrong}/${p.total} 题次</summary><p>主要错因　${esc(p.cause)}（${p.causeCount} 题次）　·　错题率 ${p.rate}%</p><p>${p.number?'第 '+esc(p.number)+' 题出错最多，共 '+p.count+' 人。':''}${p.repeat?'其中该考点反复出错 '+p.repeat+' 人。':''}</p></details>`).join('')}`:''}
      <p class="budFoot">同一人每份作业只看最新一次提交，未定稿不计入成绩。对照此前 ${r.history} 份同科定稿作业，${r.repeat} 人在相同考点再次出错。</p>`;
  }
  function follow(r){
    return `<div class="budIntro">${face()}<div><h3>${r.duePeople?'今天有 '+r.duePeople+' 人要跟进':'今天没有到期未交的练习'}</h3>
      <p>${r.subject?esc(r.subject):'当前学科'} · 已开课 ${r.lessons.length} 节。完成至少三轮且最近两次均答对、未标记猜测的有 ${r.stable} 人次。</p></div></div>
      ${r.lessons.map(l=>`<section class="budLesson"><div class="budTitle"><h3>${esc(l.point)}</h3><span>三轮完成 ${l.done}/${l.total} 人</span></div>
      <small>${esc(l.title)}</small><p>${l.matched?'原先做错且已练习的 '+l.matched+' 人中，最近一次答对 '+l.changed+' 人。':'暂无可以对照的作答。'}${l.relapse?'最近由对转错 '+l.relapse+' 人。':''}</p>
      <div class="row">${l.eligible?`<button class="btn red sm" onclick="warmupEditor(${l.id},true)">为 ${l.eligible} 人准备回练</button>`:''}
      ${l.due?`<button class="btn sm" onclick="openLesson(${l.id},false,'paper')">登记到期练习 · ${l.due} 人</button>`:''}
      <button class="quietLink" onclick="openLesson(${l.id},false,'follow')">看三轮变化 ${icon('arrow')}</button></div></section>`).join('')||'<p class="empty">确认开课后，我会根据每个人的实际作答安排两次复测。</p>'}
      <p class="budFoot">答错次日再练，猜对隔两天验证。其他答对的同学通常隔三天、四天再练。旧课沿用原排期。三轮后仍答错或猜对的同学可安排回练和延时验证。</p>`;
  }
  function roster(r){
    return `<div class="budTitle"><h3>${r.priority} 人建议优先关注</h3><span>共 ${r.total} 人</span></div>
      <p class="budFoot">相同考点反复错，或有讲评课最近一次答错、猜对。未提交单独列出，不能据此判断掌握程度。</p>
      <div class="row"><input id="budFind" type="search" aria-label="搜索学生" placeholder="姓名或学号" oninput="mentor.filter()">
      <select id="budGroup" aria-label="跟进范围" onchange="mentor.filter()"><option value="">全部学生</option><option value="priority">优先关注</option><option value="due">到期未交</option><option value="missing">未交作业</option></select></div>
      ${r.people.map((p,i)=>`<details class="budLearner" data-i="${i}"><summary><b>${esc(p.name)}</b> <small>${esc(p.no)}</small>
      <span>${p.score!=null?p.score+' 分':p.sid?'待处理':'未提交'}</span>${p.priority?'<em>需关注</em>':p.due?'<em>待复测</em>':''}</summary>
      <p>${p.again.length?'反复出错　'+esc(p.again.join('、'))+'。':''}${p.focus?'本次「'+esc(r.points[0].point)+'」答对 '+(p.focus.total-p.focus.wrong)+'/'+p.focus.total+' 题。':''}</p>
      <p><b>建议</b>　${esc(p.action)}</p>
      ${p.signals.map(s=>`<div class="budTrace"><b>${esc(s.point)}</b> <span>${s.path.map(n=>n?'✓':'×').join(' › ')||'尚无作答'}</span>　${s.stable?'最近两次稳定答对':esc(s.signal)}
      ${s.due?' · '+s.due+(s.ready?' 已到期':' 复测'):s.eligible?' · 建议回练':''}</div>`).join('')||'<p>暂时没有同科复测记录。</p>'}
      <div class="row">${p.sid?`<button class="btn sm" onclick="openSub(${p.sid})">看本次作业</button>`:''}<button class="btn sm" onclick="openStudent(${p.uid})">查看错题本</button></div></details>`).join('')}
      <div id="budEmpty" hidden>没有匹配的学生</div>`;
  }
  function filter(){
    const q=$('budFind').value.toLowerCase().trim(),k=$('budGroup').value;
    let count=0;
    for(const d of document.querySelectorAll('.budLearner')){
      const p=current().people[+d.dataset.i];
      d.hidden=!String(p.name+' '+p.no).toLowerCase().includes(q)||!!k&&!(k==='missing'?!p.sid:p[k]);
      if(!d.hidden)count++;
    }
    $('budEmpty').hidden=count>0;
  }
  async function prepare(){
    const r=current();
    if(!r||working(r))return;
    const owner=S;
    S.makingBrief=S.tid;
    S.requestBrief=null;
    r.deck.state='working';updateHero();paint();
    try{
      const result=await postJSON(path()+'/prepare',{fingerprint:r.fingerprint});
      if(current()!==r)return;
      if(result.state==='ready'){r.deck=result;paint();updateHero()}
      else{later();toast('小萌芽正在备课，可以继续其他工作')}
    }catch(e){
      if(current()===r){r.deck.state='failed';paint();updateHero();refresh()}
      toast(e.message);
    }finally{owner.makingBrief=null}
  }
  async function auto(input){
    input.disabled=true;
    try{
      await postJSON(path()+'/auto',{enabled:input.checked});
      await refresh();toast(input.checked?'收齐后将自动准备课件，开课前请先核对':'已取消自动备课');
    }catch(e){input.checked=!input.checked;toast(e.message)}
    finally{input.disabled=false}
  }
  function plan(l){
    const counts=[0,1,2].map(i=>l.people.filter(p=>p.level===i).length);
    return `<div class="budPlan"><strong>小萌芽的课堂安排</strong>
      <p>先讲 ${esc(l.point)}${l.example.more?.length?'，再对照 '+esc(l.example.more.map(x=>x.point).join('、')):''}。主考点分层练习安排给 ${l.people.length} 人。</p>
      <div class="row">${counts.map((n,i)=>`<span>${levels[i]} ${n} 人</span>`).join('')}</div>
      <p>确认开课后，当堂题进入成长计划。第一次答错隔 1 天复测，猜对隔 2 天，其他答对隔 3 天。第二次根据实际作答再次排期，也可登记纸笔结果。</p></div>`;
  }
  return {face,hero,chart,plan,mount,refresh,open,page,auto,prepare,filter,reset};
})();
