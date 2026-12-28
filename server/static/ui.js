// 站内共用的 24 × 24 线性图标。路径只由本文件提供。
const uiPaths = {
    home:'M3 10l9-7 9 7v10H15v-7H9v7H3z',
    screen:'M3 4h18v13H3zM12 17v4m-4 0h8M9 8l6 3-6 3z',
    tray:'M3 13l3-9h12l3 9v7H3zM3 13h5l1 3h6l1-3h5',
    verify:'M10 4H4v16h16v-8M9 15l1-4 9-9 3 3-9 9z',
    bars:'M4 20V9m8 11V4m8 16v-7',more:'M4 12h1m6 0h1m6 0h1',
    audit:'M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-5',
    person:'M5 21v-2a7 7 0 0 1 14 0v2M12 11a4 4 0 1 1 0-8 4 4 0 0 1 0 8',
    staff:'M2 8l10-5 10 5-10 5zM6 10v7q6 5 12 0v-7M22 8v7',
    sliders:'M3 7h3m5 0h10M3 17h10m5 0h3M6 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M13 17a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0',
    grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    down:'M6 9l6 6 6-6',right:'M9 6l6 6-6 6',
    refresh:'M20 9a8.5 8.5 0 1 0 0 6M20 4v5h-5',
    seed:'M12 21v-7C5 14 3 10 3 5c6 0 9 3 9 9 0-8 4-11 10-11 0 7-4 11-10 11',
    plus:'M5 12h14M12 5v14', draw:'M4 6h3q2 0 5 6t5 6h4m-3-3 3 3-3 3M4 18h3q2 0 3-2m4-8q1-2 3-2h4m-3-3 3 3-3 3',
    group:'M4 21v-2a6 6 0 0 1 12 0v2M10 11a4 4 0 1 1 0-8 4 4 0 0 1 0 8M17 4q6 4 0 7m1 3q4 1 4 7',
    export:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
    camera:'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
    book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
    arrow:'M4 12h16m-6-6 6 6-6 6', check:'m5 12 4 4 10-10',
    clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2' ,
    pen:'M4 20l4-1L21 6l-3-3L5 16z M15 6l3 3',
    cross:'M5 5l14 14M19 5L5 19', tick:'M3 12l6 6L21 5',
    erase:'M5 18l-3-3L14 3l7 7-10 10H7z M8 9l7 7M9 20h12',
    move:'M12 2v20M2 12h20M8 6l4-4 4 4M18 8l4 4-4 4M16 18l-4 4-4-4M6 16l-4-4 4-4',
    eye:'M2 12Q12-4 22 12Q12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    hidden:'M3 3l18 18M9 5q8-2 13 7l-3 4M6 7l-4 5q6 10 14 6M10 10a3 3 0 0 0 4 4',
    left:'M14 6l-6 6 6 6', back:'M20 12H4l6-6m-6 6 6 6',
    menu:'M3 5h18M3 12h18M3 19h18', up:'M12 20V4l-7 7m7-7 7 7',
    panel:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2zM9 4v16',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
    exit:'M10 4H4v16h6M10 12h11m-5-5 5 5-5 5',stop:'M6 6h12v12H6z',
    minus:'M5 12h14', chat:'M6 4h12q3 0 3 3v8q0 3-3 3H9l-6 4V7q0-3 3-3zM7 9h10m-10 4h6',
    photo:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM3 17l5-5 4 4 4-4 5 5M16 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0'
};
function icon(name){
  return `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${uiPaths[name]}"/></svg>`;
}
const symbolMark='<img class="zhiyaMark" src="/zhiya.svg" width="32" height="32" alt="">';
const brand=symbolMark+'知芽';
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));

// 两个入口共用同一表单，凭据仅保留在当前表单内。
function showAccess(root,done,mode='teacher'){
  const signup=mode==='register', student=mode==='student', chat=location.pathname==='/agent';
  const title=signup?'注册班主任账号':chat?'登录小萌芽':'欢迎回来';
  root.innerHTML=`<section class="access"><div class="accessSheet">
     <aside class="gardenCover">
       <div class="logo">${brand}</div>
       <p>每一道错题，<br>都会长成<em>新芽。</em></p>
       <svg class="garden" viewBox="0 0 500 296" aria-hidden="true" fill="none">
         <circle cx="360" cy="117" r="51" fill="#f8db93"/>
         <path d="M0 133C113 110 182 200 291 168S427 100 500 99V296H0Z" fill="#bbdfc7"/>
         <path d="M0 212Q136 122 289 178T500 177V296H0" fill="#8ac7a6"/>
         <path d="M0 252C139 231 323 197 500 230V296H0Z" fill="#52a987"/>
         <path d="M0 246Q120 278 287 244T500 202V296H0" fill="#258367"/>
         <ellipse cx="247" cy="245" rx="152" ry="10" fill="#11654e" opacity=".32"/>
         <path d="M250 245Q214 222 89 233L134 172L250 184L366 172L411 233Q286 222 250 245Z" fill="#0a5344" stroke="#0a5344" stroke-width="8" stroke-linejoin="round"/>
         <path d="M250 240Q209 216 95 228L133 172L250 186L367 172L405 228Q291 216 250 240" fill="#ebd6a2"/>
         <path d="M250 233Q197 207 97 222L135 164Q205 151 250 184Q295 151 365 164L403 222Q303 207 250 233" fill="#fff6de"/>
         <path d="M250 227Q205 189 110 211L145 153Q205 135 250 184Q295 135 355 153L390 211Q295 189 250 227" fill="#fffefa"/>
         <path d="M250 227V184Q291 140 355 153L390 211Q302 190 250 227" fill="#fff9ea"/>
         <path d="M316 204L334 204L358 248L345 242L338 251Z" fill="#efa44c"/>
         <path d="M250 196Q229 119 300 78" stroke="#11684d" stroke-width="6" stroke-linecap="round"/>
         <path d="M253 134C250 68 291 39 350 38C346 93 322 122 253 134" fill="#41a766"/>
         <path d="M253 134Q329 109 350 38Q349 120 253 134" fill="#1d875c"/>
         <path d="M248 158C198 160 166 136 156 88C215 85 242 109 248 158" fill="#198565"/>
         <path d="M248 158Q182 143 156 88Q168 166 248 158" fill="#076b52"/>
         <path d="M248 157Q227 119 182 102M255 133Q273 96 322 60" stroke="#b7d993" stroke-linecap="round" stroke-width="2"/>
       </svg>
     </aside>
    <form class="accessForm" method="post">
      <header><h1>${title}</h1></header>
      ${signup?'':`<div class="roleSwitch" role="group" aria-label="登录身份">
        <button type="button" data-mode="teacher" aria-pressed="${!student}">教师</button>
        <button type="button" data-mode="student" aria-pressed="${student}">学生</button>
      </div>`}
      ${signup?`<label>教师姓名<input name="name" autocomplete="name" id="lg-name" maxlength="24" required></label>
        <label>新班级名称<input name="classroom" id="lg-class" autocomplete="off" maxlength="40" placeholder="例如 高一（3）班" required></label>`:''}
      <label>${student?'学号':'账号'}<input type="text" name="username" id="lg-user" autocomplete="username" autocapitalize="none" spellcheck="false"
        ${signup?'minlength="4" maxlength="32" placeholder="4 至 32 位字母、数字或下划线"':''} required></label>
      <div class="secret"><label for="lg-pass">密码</label>
        <input name="password" id="lg-pass" type="password" ${signup?'minlength="10" maxlength="128" placeholder="至少 10 位" autocomplete="new-password"':'autocomplete="current-password"'} required>
        <button type="button" aria-label="显示密码" aria-pressed="false" class="reveal">${icon('eye')}</button></div>
      <div id="lg-err" role="alert"></div>
      <button class="enter" type="submit">${signup?'注册并创建班级':'登录'}</button>
      <footer>${student?'忘记密码请联系班主任':signup?'已有账号？<button type="button" data-mode="teacher">返回登录</button>':'<button type="button" data-mode="register">注册班主任账号</button>'}
      ${chat?'<a href="/">返回知芽</a>':''}</footer>
    </form></div></section>`;
  const form=root.querySelector('form'),password=form.elements.password,err=form.querySelector('#lg-err');
  const reveal=form.querySelector('.reveal'), enter=form.querySelector('.enter');
  if(matchMedia('(pointer:fine)').matches)form.querySelector('input').focus();
  reveal.onclick=()=>{
    const shown=password.type==='password';
    password.type=shown?'text':'password';
    reveal.setAttribute('aria-pressed',String(shown));
    reveal.setAttribute('aria-label',shown?'隐藏密码':'显示密码');
    reveal.innerHTML=icon(shown?'hidden':'eye');
  };
  form.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>showAccess(root,done,b.dataset.mode));
  form.oninput=()=>err.textContent='';
  form.onsubmit=async event=>{
    event.preventDefault();
    if(enter.disabled)return;
    const fields=Object.fromEntries(new FormData(form));
    fields.username=fields.username.trim();
    const label=enter.textContent;
    enter.textContent=signup?'正在注册…':'正在登录…';
    form.querySelectorAll('button').forEach(b=>b.disabled=true);
    err.textContent='';
    try{
      if(signup)await tabSession.register(fields);
      else await tabSession.login(mode,fields.username,fields.password);
      form.reset();
      await done();
    }catch(e){
      err.textContent=e.message||'连接失败，请稍后重试';
      form.querySelectorAll('button').forEach(b=>b.disabled=false);
      enter.textContent=label;
    }
  };
}
