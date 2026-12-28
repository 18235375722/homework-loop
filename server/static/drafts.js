// 仅在服务器确认前保留本机副本。每次编辑都带上它所基于的版本，避免乱序保存。
const drafts=(()=>{
  const editors=new Map();
  const revision=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
  const prefix=()=>`zhiya.review.${S.state.teacherId}.`;
  const keyFor=(sid,kind)=>prefix()+sid+'.'+kind;
  const read=key=>{try{return JSON.parse(localStorage.getItem(key))}catch{return null}};
  function remove(key,version){
    try{if(read(key)?.version===version)localStorage.removeItem(key)}catch{}
  }
  function editor(sid,kind,meta,published,status,button,discard){
    const key=keyFor(sid,kind), path=`/api/subs/${sid}/drafts/${kind}`, session=S;
    let value=meta.value??published, has=meta.value!==undefined, outdated=!!meta.outdated;
    let version=meta.version, source=meta.source;
    let pending=null,flight=null,timer=0,started=0,busy=false,stored=false,blocked=false;
    const local=read(key);
    if(local?.version===version)remove(key,version);
    else if(local?.version&&Array.isArray(local.expected)){
      if(local.expected.includes(version)||confirm('另一台设备也改过草稿。确定使用本机版本替换服务器草稿？取消将使用服务器版本并舍弃本机副本。')){
        outdated=outdated||local.source!==source;
        pending={...local,source,expected:[version],outdated};
        value=pending.value;has=stored=true;
      }else remove(key,local.version);
    }
    function note(text){
      status.textContent=text;
      button.disabled=!has||busy;
      discard.hidden=kind==='summary'&&!has;
      discard.disabled=busy||!has;
      if(kind==='ink'&&$('inkEntry')&&status.isConnected)$('inkEntry').textContent=has?'批注草稿':published.length?'继续批注':'卷面批注';
    }
    function cache(){
      try{localStorage.setItem(key,JSON.stringify(pending));stored=true}
      catch{stored=false}
    }
    function schedule(delay){
      clearTimeout(timer);
      timer=setTimeout(()=>flush(),delay);
    }
    function edit(next){
      if(busy)return;
      has=true;value=next;
      const expected=[version];
      if(flight&&flight.version!==version)expected.push(flight.version);
      pending={version:revision(),expected,source,value,outdated,room:S.state.view.room,tid:$('subScore')?.submission?.task_id||S.tid};
      cache();
      note(blocked?'版本冲突，请重新打开':stored?'正在同步草稿…':'正在保存草稿…');
      started ||= Date.now();
      if(!blocked)schedule(Math.min(500,Math.max(0,2000-(Date.now()-started))));
    }
    async function send(body,leaving=false){
      const raw=JSON.stringify(body);
      return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:raw,
        keepalive:leaving&&raw.length<55000});
    }
    async function flush(leaving=false){
      clearTimeout(timer);
      if(session!==S||blocked||!tabSession.active)return false;
      if(flight){
        if(!await flight.done)return false;
        return flush(leaving);
      }
      if(!pending)return true;
      started=0;
      const snapshot=pending;
      const done=send(snapshot,leaving).then(()=>{
        version=snapshot.version;
        remove(key,version);
        if(pending===snapshot){
          pending=null;
          note(outdated?'草稿已存 · 发布前请核对':'草稿已自动保存');
        }else if(pending){
          pending.expected=[version];
          cache();
        }
        if(!status.isConnected&&session===S&&S.tab==='studio'&&!$('mask').classList.contains('on'))refreshState();
        return true;
      }).catch(e=>{
        blocked=[400,404,409,413].includes(e.status);
        note(blocked?e.message:stored?'已暂存本机 · 等待同步':'保存失败 · 请勿关闭');
        if(!blocked&&status.isConnected)schedule(5000);
        return false;
      }).finally(()=>{flight=null});
      flight={version:snapshot.version,done};
      return done;
    }
    async function finish(op){
      if(busy||!has)return false;
      if(op==='discard'&&!confirm('放弃这份草稿？学生看到的内容不会改变。'))return false;
      if(op==='publish'&&outdated&&!confirm('已有其他老师更新了学生可见的版本。确认用你的草稿覆盖该版本并发布吗？'))return false;
      busy=true;
      note(op==='publish'?'正在发布…':'正在放弃草稿…');
      try{
        if(op==='publish'&&!await flush())return false;
        if(op==='discard'){
          clearTimeout(timer);
          if(flight)await flight.done;
        }
        const result=await send({op,version:revision(),expected:[version],source,replace:outdated});
        if(pending)remove(key,pending.version);
        pending=null;version=result.version;source=result.source;
        if(op==='publish')published=value;
        else value=published;
        has=outdated=blocked=false;
        note(op==='publish'?'已发布，学生可见':'草稿已放弃');
        return true;
      }catch(e){note(e.message||'操作失败，草稿已保留');return false}
      finally{busy=false;button.disabled=!has;discard.disabled=!has}
    }
    function leave(){
      if(busy)return false;
      if(pending&&!stored){
        note('无法在本机暂存，请等同步完成');
        flush();
        return false;
      }
      flush(true);
      editors.delete(key);
      return true;
    }
    const current={edit,flush,finish,leave,get value(){return value},get has(){return has},
      get unsafe(){return pending&&!stored},get busy(){return busy}};
    editors.set(key,current);
    note(pending?'已恢复本机草稿':outdated?'已恢复草稿 · 发布前请核对':has?'已恢复草稿':kind==='summary'?'自动存草稿，发布后学生可见':published.length?'已发布':'自动存草稿');
    if(pending)schedule(0);
    return current;
  }
  function bindSummary(s){
    const field=$('sum-txt'), send=$('sumSend'), discard=$('sumDiscard');
    const draft=editor(s.id,'summary',s.draft,s.summary||'',$('sumState'),send,discard);
    field.value=draft.value;
    field.reviewDraft=draft;
    field.oninput=()=>draft.edit(field.value);
    field.onblur=()=>draft.flush();
    async function finish(op){
      field.readOnly=true;
      try{
        if(await draft.finish(op)){
          if($('subScore'))$('subScore').dirty=true;
          field.value=draft.value;
          if(op==='publish')$('summaryTitle').textContent='评语（老师已改）';
        }
      }finally{field.readOnly=false}
    }
    send.onclick=()=>finish('publish');
    discard.onclick=()=>finish('discard');
  }
  const flushAll=()=>Promise.all([...editors.values()].map(d=>d.flush(true)));
  window.addEventListener('online',flushAll);
  window.addEventListener('pagehide',flushAll);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)flushAll()});
  window.addEventListener('beforeunload',e=>{
    if(tabSession.active&&[...editors.values()].some(d=>d.unsafe)){
      e.preventDefault();e.returnValue='';
    }
  });
  function list(rooms=[]){
    const rows=[...(S.state.drafts||[])];
    try{
      const start=prefix();
      for(let i=0;i<localStorage.length;i++){
        const k=localStorage.key(i);
        if(!k?.startsWith(start))continue;
        const [id,kind]=k.slice(start.length).split('.'),sid=Number(id),local=read(k);
        if(!Number.isSafeInteger(sid)||!local)continue;
        if(local.room!==S.state.view.room||!S.state.tasks.some(t=>t.id===local.tid)){
          const room=S.state.view.classes?.find(r=>r.id===local.room);
          if(room&&!rooms.some(r=>r.id===room.id))rooms.push(room);
          continue;
        }
        if(!rows.some(r=>r.sid===sid&&r.kind===kind))rows.unshift({sid,kind,task_id:local.tid,title:'本机待同步'});
      }
    }catch{}
    return rows;
  }
  function banner(){
    const rooms=[...(S.state.draftRooms||[])], rows=list(rooms);
    const links=rows.map(r=>`<button class="draftLink" onclick="drafts.resume(${Number(r.sid)},'${r.kind==='ink'?'ink':'summary'}')">
      <span>${esc(r.name)}　${esc(r.title)}</span><b>${r.kind==='ink'?'卷面批注':'评语'} ${icon('right')}</b></button>`);
    const other=rooms.map(r=>`<button class="btn sm" onclick="chooseRoom(${r.id},'')">${esc(r.name)} · ${r.n?r.n+' 份草稿':'本机待同步'}</button>`);
    if(!links.length&&!other.length)return '';
    return `<section class="draftBox"><div class="row"><strong>继续批改</strong><span class="muted">仅自己可见，发布后学生可见</span></div>
      ${links[0]||''}${links.length>1?`<details><summary>其余 ${links.length-1} 份草稿</summary>${links.slice(1).join('')}</details>`:''}
      ${other.length?`<div class="row">${other.join('')}</div>`:''}</section>`;
  }
  async function resume(sid,kind){
    const row=list().find(r=>r.sid===sid&&r.kind===kind);
    if(!row)return refreshState();
    if(S.tid!==row.task_id)await refreshState(row.task_id);
    if(S.tid!==row.task_id)return;
    await openSub(row.sid);
    if(+$('modal').dataset.sid!==row.sid||!$('mask').classList.contains('on'))return;
    if(row.kind==='ink')await openInk(row.sid);
    else $('sum-txt')?.scrollIntoView({block:'center'});
  }
  return {editor,bindSummary,flushAll,banner,resume};
})();
