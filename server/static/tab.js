// 同一标签页的刷新可继续会话。普通导航、返回缓存、复制标签页都从登录页开始。
const tabSession=(()=>{
  // 仅工作台主动创建的同源对话框能使用父页的请求方法。独立打开 /agent 仍走原有登录流程。
  if(location.pathname==='/agent'&&window.frameElement?.zhiyaTutor){
    return window.frameElement.zhiyaTutor;
  }
  const slot='zhiya.resume.'+location.pathname, handoff='zhiya.openTutor', signal='zhiya.accountChange';
  const nav=performance.getEntriesByType('navigation')[0];
  const reload=nav?nav.type==='reload':performance.navigation?.type===1;
  let key='', readView=()=>({}), view={}, leaving=false;
  function take(name){
    try{
      const value=sessionStorage.getItem(name);
      sessionStorage.removeItem(name);
      return value;
    }catch{return null}
  }
  const saved=take(slot);
  if(reload&&saved){
    try{
      const entry=JSON.parse(saved);
      if(entry.key&&entry.view){key=entry.key;view=entry.view}
    }catch{}
  }else if(location.pathname==='/agent'){
    const invite=take(handoff);
    if(window.opener&&nav?.type==='navigate'&&invite){
      try{const link=JSON.parse(invite);key=link.key;view.task=link.task}catch{}
    }
  }
  history.scrollRestoration='manual';
  function notify(){
    // 广播只发送变更通知，不在持久存储中保存会话或账号。
    try{localStorage.setItem(signal,String(Date.now())+Math.random())}catch{}
  }
  function lock(){
    if(leaving)return;
    leaving=true;
    key='';
    take(slot);
    document.documentElement.style.visibility='hidden';
    location.replace(location.pathname);
  }
  addEventListener('storage',e=>{if(e.key===signal&&key)lock()});
  addEventListener('pagehide',e=>{
    if(key&&!leaving&&!e.persisted){
      try{sessionStorage.setItem(slot,JSON.stringify({key,view:readView()}))}catch{}
    }
    if(e.persisted)document.documentElement.style.visibility='hidden';
  });
  addEventListener('pageshow',e=>{if(e.persisted)lock()});
  async function request(path,options={}){
    if(!key||leaving)throw new Error('请重新登录');
    const headers=new Headers(options.headers);
    headers.set('X-Zhiya-Tab',key);
    const r=await fetch(path,{...options,headers,mode:'same-origin',credentials:'same-origin'});
    if(r.status===401){lock();throw new Error('请重新登录')}
    return r;
  }
  async function authenticate(url,data){
    const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...data,client:'tab'})});
    const j=await r.json();
    if(!r.ok||!j.ok||!j.tab)throw new Error(j.error||'登录失败');
    key=j.tab;
    notify();
  }
  async function logout(){
    const controller=new AbortController();
    const pending=request('/api/logout',{method:'POST',keepalive:true,signal:controller.signal});
    key='';
    take(slot);
    notify();
    document.documentElement.style.visibility='hidden';
    const timeout=setTimeout(()=>controller.abort(),4000);
    try{await pending}catch{}finally{clearTimeout(timeout)}
    lock();
  }
  function tutorWindow(task){
    if(!key||leaving)return false;
    // 桌面端保留单独窗口。存储不可用或窗口被拦截时由工作台改为页内打开。
    try{
      sessionStorage.setItem(handoff,JSON.stringify({key,task}));
      return !!window.open('/agent','_blank');
    }catch{return false}
    finally{take(handoff)}
  }
  const login=(role,username,password)=>authenticate('/api/login',{role,username,password});
  const register=data=>authenticate('/api/register',data);
  return {request,login,register,logout,tutorWindow,get active(){return !!key},view,remember(fn){readView=fn}};
})();
