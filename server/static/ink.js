// 批注层与原卷共用坐标系。只把点、颜色和线宽送到服务器。
async function openInk(sid){
  if($('inkDialog'))return;
  const teacher=S.role==='teacher', entry=$('inkEntry');
  const dialog=document.createElement('dialog');
  dialog.id='inkDialog';
  dialog.dataset.sid=sid;
  dialog.setAttribute('aria-label',teacher?'卷面批注':'老师批注');
  const tools=[
    ['pen','手写','M4 20l4-1L21 6l-3-3L5 16z M15 6l3 3'],
    ['tick','打勾','M3 12l6 6L21 5'],['cross','打叉','M5 5l14 14M19 5L5 19'],
    ['erase','橡皮','M5 18l-3-3L14 3l7 7-10 10H7z M8 9l7 7M9 20h12'],
    ['move','移动','M12 2v20M2 12h20M8 6l4-4 4 4M18 8l4 4-4 4M16 18l-4 4-4-4M6 16l-4-4 4-4']
  ];
  const colors={red:'#d92338',green:'#018457',blue:'#205ed1'};
  dialog.innerHTML=`<div class="inkHead">
    <button id="inkBack" type="button">‹ 返回</button>
    <strong>${teacher?'卷面批注':'老师批注'}</strong>
    <span id="inkState" role="status">正在读卷…</span>
    ${teacher?'<button class="btn red" id="inkSave" disabled>保存批注</button>':''}
    </div>
    ${teacher?`<div id="inkTools" hidden>
      <div class="inkGroup">${tools.map(([key,label,path])=>`<button data-tool="${key}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>${label}</button>`).join('')}</div>
      <div class="inkGroup">${Object.keys(colors).map((c,i)=>`<button aria-label="${['红笔','绿笔','蓝笔'][i]}" data-color="${c}" style="--pen:${colors[c]}"></button>`).join('')}
      <select aria-label="笔画粗细" id="inkWidth"><option value="3">细笔</option><option selected value="6">中笔</option><option value="10">粗笔</option></select></div>
      <div class="inkGroup"><button id="inkUndo">撤销</button><button id="inkRedo">重做</button><button id="inkClear">清空</button></div>
    </div>`:''}
    <div class="inkViewport"><div class="inkPaper" hidden></div></div>
    <div class="inkFoot"><span id="inkHint"></span><button id="inkMinus" aria-label="缩小">−</button><button id="inkFit" title="适合宽度">100%</button><button id="inkPlus" aria-label="放大">＋</button></div>`;
  document.body.append(dialog);
  dialog.showModal();
  const view=dialog.querySelector('.inkViewport'), paper=dialog.querySelector('.inkPaper');
  const status=$('inkState'), url='/api/subs/'+sid+'/ink';
  let dirty=false, busy=false, active=null;
  function unload(e){
    if(tabSession.active&&(dirty||active)){e.preventDefault();e.returnValue=''}
  }
  function exit(){
    if(busy||((dirty||active)&&!confirm('还有批注未保存，放弃修改并返回吗？')))return;
    window.removeEventListener('beforeunload',unload);
    dialog.close();
    dialog.remove();
  }
  dialog.oncancel=e=>{e.preventDefault();exit()};
  $('inkBack').onclick=exit;
  const svgNode=(tag,attrs={})=>{
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs))node.setAttribute(k,v);
    return node;
  };
  // 文字答卷按固定字宽折行，手机和电脑上每一行的位置一致。
  function textSheet(lines){
    const base=svgNode('svg');
    let y=72;
    function write(str,size,color){
      let line='',n=0;
      function flush(){
        const text=svgNode('text',{x:54,y,fill:color,'font-size':size});
        text.textContent=line;
        base.append(text);
        y+=size+17;line='';n=0;
      }
      for(const ch of str){
        const units=ch.charCodeAt(0)<128 ? 0.68 : 1;
        if(ch==='\n'||(n+units)*size>880)flush();
        if(ch!=='\n'){line+=ch;n+=units}
      }
      flush();
    }
    write('作答整理',36,'#08795c');
    for(const [no,q,a] of lines){
      base.append(svgNode('path',{d:`M54 ${y}h892`,stroke:'#ceded7','stroke-width':2}));
      y+=58;
      write(`${no}. ${q||'学生作答'}`,28,'#50635c');
      write('答　'+(a||'—'),32,'#142e27');
      y+=40;
    }
    base.setAttribute('viewBox',`0 0 1000 ${y+80}`);
    paper.append(base);
    return y+80;
  }
  let data,H;
  try{
    data=await api(url);
    if(!dialog.isConnected)return;
    if(data.paper.photo){
      const img=new Image();
      img.alt='作业原卷';
      img.src=await photoURL('/uploads/'+encodeURIComponent(data.paper.photo));
      await img.decode();
      H=1000*img.naturalHeight/img.naturalWidth;
      paper.append(img);
    }else H=textSheet(data.paper.lines);
    if(!dialog.isConnected)return;
  }catch(e){
    if(dialog.isConnected)status.textContent='无法打开卷面，请返回重试';
    return;
  }
  const layer=svgNode('svg',{class:'inkLayer',viewBox:`0 0 1000 ${H}`,preserveAspectRatio:'none'});
  paper.append(layer);
  paper.hidden=false;
  let marks=data.marks, saved=marks, zoom=1, tool=teacher?'pen':'move', color='red';
  const undo=[], redo=[];
  function resize(next){
    const x=(view.scrollLeft+view.clientWidth/2-paper.offsetLeft)/paper.offsetWidth;
    const y=(view.scrollTop+view.clientHeight/2-paper.offsetTop)/paper.offsetHeight;
    zoom=Math.max(1,Math.min(4,next));
    paper.style.width=`min(${zoom*100}%,${zoom*980}px)`;
    view.scrollLeft=paper.offsetLeft+x*paper.offsetWidth-view.clientWidth/2;
    view.scrollTop=paper.offsetTop+y*paper.offsetHeight-view.clientHeight/2;
    $('inkFit').textContent=Math.round(zoom*100)+'%';
  }
  $('inkPlus').onclick=()=>resize(zoom+.5);
  $('inkMinus').onclick=()=>resize(zoom-.5);
  $('inkFit').onclick=()=>resize(1);
  dialog.restorePosition=pos=>{
    resize(pos.zoom);
    view.scrollTop=pos.y;
    view.scrollLeft=pos.x;
  };
  function coords(points){
    let str='';
    for(let i=0;i<points.length;i+=2)str+=points[i]/10+','+points[i+1]*H/10000+' ';
    return str;
  }
  const nodes=new WeakMap();
  function strokeNode(mark,index){
    let existing=nodes.get(mark);
    if(existing){
      existing.dataset.mark=index;
      existing.style.display='';
      if(!existing.isConnected)layer.append(existing);
      return existing.firstElementChild;
    }
    const group=svgNode('g',{'data-mark':index});
    const line=svgNode('polyline',{points:coords(mark.points),stroke:colors[mark.color],'stroke-width':mark.width});
    group.append(line);
    if(teacher){
      const hit=line.cloneNode();
      hit.setAttribute('stroke','transparent');
      hit.setAttribute('stroke-width',Math.max(24,mark.width*3));
      group.append(hit);
    }
    layer.append(group);
    nodes.set(mark,group);
    return line;
  }
  function renderMarks(){
    // 连续书写时保留已有图元，撤销或擦除后再按顺序复用。
    if(layer.childElementCount!==marks.length)layer.replaceChildren();
    marks.forEach(strokeNode);
    if(!teacher)return;
    dirty=marks!==saved;
    status.textContent=dirty?'有修改未保存':marks.length?'已保存':'未添加笔迹';
    $('inkUndo').disabled=!undo.length;
    $('inkRedo').disabled=!redo.length;
    $('inkClear').disabled=!marks.length;
    $('inkSave').disabled=busy||!dirty;
  }
  renderMarks();
  if(!teacher){
    status.textContent=marks.length?'只读':'暂无批注';
    $('inkHint').textContent='可放大查看老师的笔迹';
    return;
  }
  window.addEventListener('beforeunload',unload);
  const toolbar=$('inkTools');
  toolbar.hidden=false;
  function select(){
    for(const btn of toolbar.querySelectorAll('[data-tool],[data-color]')){
      btn.setAttribute('aria-pressed',btn.dataset.tool===tool||btn.dataset.color===color);
    }
    layer.dataset.tool=tool;
    $('inkHint').textContent=({pen:'手写圈画 · 选「移动」翻卷',move:'拖动翻卷 · 选「手写」落笔',erase:'擦过笔迹即可整笔移除'})[tool]||'点按盖章 · 改分请用判对或判错';
  }
  select();
  toolbar.onclick=e=>{
    if(active)return;
    const btn=e.target.closest('button');
    if(btn?.dataset.tool)tool=btn.dataset.tool;
    if(btn?.dataset.color){
      color=btn.dataset.color;
      if(tool==='erase'||tool==='move')tool='pen';
    }
    select();
  };
  function change(next){
    undo.push(marks);
    if(undo.length>60)undo.shift();
    redo.length=0;
    marks=next;
    renderMarks();
  }
  $('inkUndo').onclick=()=>{if(!active&&undo.length){redo.push(marks);marks=undo.pop();renderMarks()}};
  $('inkRedo').onclick=()=>{if(!active&&redo.length){undo.push(marks);marks=redo.pop();renderMarks()}};
  $('inkClear').onclick=()=>{if(!active&&confirm('清空这份作业上的全部笔迹？保存后学生也将看不到批注。'))change([])};
  $('inkSave').onclick=async()=>{
    if(busy||active||!dirty)return;
    const snapshot=marks;
    busy=true;
    $('inkSave').disabled=true;
    status.textContent='保存中…';
    try{
      const result=await api(url,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({rev:data.rev,key:data.key,marks:snapshot})});
      data.rev=result.rev;
      saved=snapshot;
      if(entry?.isConnected)entry.textContent=saved.length?'继续批注':'卷面批注';
      if($('subScore'))$('subScore').dirty=true;
      busy=false;
      renderMarks();
      if(!dirty)status.textContent=saved.length?'已保存，学生可见':'已清空';
    }catch(e){
      busy=false;
      renderMarks();
      status.textContent='保存失败';
      alert('未保存，笔迹已保留在当前页面。'+e.message);
    }
  };
  const clamp=n=>Math.max(0,Math.min(10000,Math.round(n)));
  function point(e){
    const r=active.rect;
    return [clamp((e.clientX-r.left)*10000/r.width),clamp((e.clientY-r.top)*10000/r.height)];
  }
  function erase(e){
    const g=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-mark]');
    if(g&&layer.contains(g)){
      active.removed.add(+g.dataset.mark);
      g.style.display='none';
    }
  }
  layer.onpointerdown=e=>{
    if(active||e.button!==0||!e.isPrimary)return;
    if(tool==='move'&&e.pointerType!=='mouse')return;
    active={id:e.pointerId,rect:layer.getBoundingClientRect()};
    layer.setPointerCapture(e.pointerId);
    if(tool==='move'){
      active.x=e.clientX+view.scrollLeft;
      active.y=e.clientY+view.scrollTop;
      return;
    }
    if(tool==='erase'){
      active.removed=new Set();
      erase(e);
      return;
    }
    const [x,y]=point(e);
    const pts=tool==='tick'?[ -42,0,-17,27,46,-35 ]:tool==='cross'?[ -31,-31,31,31,0,0,31,-31,-31,31 ]:null;
    const points=pts?pts.map((n,i)=>clamp(i%2?y+n*10000/H:x+n*10)):[x,y,x,y];
    active.mark={color,width:+$('inkWidth').value,points};
    active.line=strokeNode(active.mark,marks.length);
  };
  layer.onpointermove=e=>{
    if(active?.id!==e.pointerId)return;
    if(tool==='move'){
      view.scrollLeft=active.x-e.clientX;
      view.scrollTop=active.y-e.clientY;
    }else if(tool==='erase')erase(e);
    else if(tool==='pen'){
      const p=active.mark.points, [x,y]=point(e);
      if(Math.abs(x-p.at(-2))+Math.abs(y-p.at(-1))*H/1000<7)return;
      p.push(x,y);
      const pt=layer.createSVGPoint();
      pt.x=x/10;pt.y=y*H/10000;
      active.line.points.appendItem(pt);
      active.line.nextElementSibling.points.appendItem(pt);
    }
  };
  layer.onlostpointercapture=layer.onpointercancel=layer.onpointerup=e=>{
    if(active?.id!==e.pointerId)return;
    const {mark,removed}=active;
    active=null;
    if(mark)change([...marks,mark]);
    else if(removed?.size)change(marks.filter((_,i)=>!removed.has(i)));
  };
}
