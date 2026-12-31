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
const budMark=`<svg viewBox="0 0 72 72" class="budFace" aria-hidden="true">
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
const brand=symbolMark+'知芽';
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));

// 两个入口共用同一表单，凭据仅保留在当前表单内。
function showAccess(root,done,mode='teacher'){
  const signup=mode==='register', student=mode==='student', chat=location.pathname==='/agent';
  const title=signup?'注册班主任账号':chat?'登录小萌芽':'欢迎回来';
  root.innerHTML=`<section class="access"><div class="accessSheet">
     <aside class="gardenCover">
       <div class="logo">${brand}</div>
       <p>每一道错题，<br>都会长成<em>新芽</em>。</p>
       <svg class="garden" viewBox="0 0 520 328" aria-hidden="true" fill="none">
  <defs>
    <linearGradient id="leaf" x2="1" y2="1"><stop stop-color="#C6F159"/><stop offset=".55" stop-color="#4DCF78"/><stop offset="1" stop-color="#00A469"/></linearGradient>
    <linearGradient id="leafDark" x2="0" y2="1"><stop stop-color="#06BE8A"/><stop offset="1" stop-color="#0a604c"/></linearGradient>
    <linearGradient id="paper"><stop stop-color="#fffef5"/><stop offset=".8" stop-color="#fffcdf"/><stop offset="1" stop-color="#e9d9ac"/></linearGradient>
    <path id="page" d="M260 251Q204 204 93 240L146 174Q218 151 260 198Z"/>
    <path id="spark" d="M0 -12Q1 0 10 0Q0 1 0 12Q-1 0 -10 0Q0 -1 0 -12"/>
  </defs>
  <circle cx="364" cy="117" r="70" fill="#FFCF5D" opacity=".8"/>
  <path d="M0 193Q52 128 144 169T343 177T520 98V328H0" fill="#B8EBC7"/>
  <path d="M0 140Q76 146 168 214T365 211T520 169V328H0" fill="#7EDBB2"/>
  <path d="M0 282Q75 176 249 250T520 211V328H0" fill="#2BB78C"/>
  <path d="M0 281Q129 333 298 271T520 262V328H0" fill="#069374"/>
  <ellipse cx="260" cy="276" rx="170" ry="20" fill="#155d49" opacity=".45"/>
  <path d="M77 251L137 181L260 207L383 181L443 251Q334 239 260 275Q186 239 77 251" fill="#104c3c" stroke="#104c3c" stroke-width="9" stroke-linejoin="round"/>
  <path d="M83 247L143 178L260 205L377 178L437 247Q342 236 260 270Q178 236 83 247" fill="#f3d497"/>
  <use href="#page" fill="url(#paper)"/><use href="#page" transform="translate(520 0) scale(-1 1)" fill="url(#paper)"/>
  <path d="M112 230Q205 201 260 251Q315 201 408 230M103 245Q191 230 253 260M417 245Q329 230 267 260" stroke="#d5b779" stroke-width="1.5"/>
  <path fill="#ffad3c" d="M318 228l22-2 17 47-13-5-8 12z"/>
    <path d="M260 226Q246 137 297 92" stroke="#176e46" stroke-width="7" stroke-linecap="round"/>
  <path d="M267 136Q250 43 366 30Q376 125 267 136" fill="url(#leaf)"/>
  <path d="M267 136Q332 115 366 30Q376 125 267 136" fill="#288653" opacity=".48"/>
  <path d="M259 170Q169 165 156 86Q252 79 259 170" fill="url(#leafDark)"/>
  <path d="M259 170Q222 124 156 86Q169 165 259 170" fill="#126a51" opacity=".6"/>
  <path d="M260 175Q235 131 178 100M265 143Q288 95 346 51" stroke="#dcf4a5" stroke-width="2" stroke-linecap="round"/>
  <g fill="#fff9d2"><use href="#spark" x="121" y="130"/><use href="#spark" x="399" y="150"/><use href="#spark" x="241" y="54"/></g>
  <g stroke="#13857A" opacity=".55" stroke-width="2"><path d="M61 89l28-29 11 40zM75 75l6 7 7-7M432 47l19 8m-5-14-9 20"/><circle cx="204" cy="35" r="5"/></g>
  <path d="M0 293Q38 308 97 286T165 328H0M421 328Q441 273 520 293V328" fill="#057761"/>
</svg>
     </aside>
    <form class="accessForm" method="post">
      <header><h1>${title}</h1></header>
      ${signup?'':`<div class="roleSwitch" role="group" aria-label="登录身份">
        <button type="button" data-mode="teacher" aria-pressed="${!student}">${icon("staff")}教师</button>
        <button type="button" data-mode="student" aria-pressed="${student}">${icon("book")}学生</button>
      </div>`}
      ${signup?`<label>教师姓名<input name="name" autocomplete="name" id="lg-name" maxlength="24" required></label>
        <label>新班级名称<input name="classroom" id="lg-class" autocomplete="off" maxlength="40" placeholder="例如 高一（3）班" required></label>`:''}
      <label>${student?'学号':'账号'}<input type="text" name="username" id="lg-user" autocomplete="username" autocapitalize="none" spellcheck="false"
        ${signup?'minlength="4" maxlength="32" placeholder="4 至 32 位字母、数字或下划线"':''} required></label>
      <div class="secret"><label for="lg-pass">密码</label>
        <input name="password" id="lg-pass" type="password" ${signup?'minlength="10" maxlength="128" placeholder="至少 10 位" autocomplete="new-password"':'autocomplete="current-password"'} required>
        <button type="button" aria-label="显示密码" aria-pressed="false" class="reveal">${icon('eye')}</button></div>
      <div id="lg-err" role="alert"></div>
      <button class="enter" type="submit">${signup?'注册并创建班级':'登录'}${icon('arrow')}</button>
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
    const label=enter.innerHTML;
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
      enter.innerHTML=label;
    }
  };
}
