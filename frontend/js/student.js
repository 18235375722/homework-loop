/* 学生端交互：进入任务 → 上传/文字 → 质检结果 → 等待发布 / 查看成绩 */

const state = { task: null, no: '', name: '', mode: 'photo', file: null, last: null };

const $ = (sel) => document.querySelector(sel);
const show = (id, on = true) => { $(id).style.display = on ? '' : 'none'; };

/* ---------- 步骤条 ---------- */
function setStep(n) {
  ['#s1', '#s2', '#s3', '#s4'].forEach((sel, i) => {
    const el = $(sel);
    el.classList.toggle('on', i + 1 === n);
    el.classList.toggle('done', i + 1 < n);
  });
}

/* ---------- 1. 进入任务 ---------- */
async function join() {
  const code = $('#in-code').value.trim().toUpperCase();
  const no = $('#in-no').value.trim();
  const name = $('#in-name').value.trim();
  const err = $('#join-err');
  err.style.display = 'none';

  if (!code || !no || !name) {
    err.textContent = '提交码、学号、姓名都要填哦';
    err.style.display = 'block';
    return;
  }

  try {
    const task = await api(`/api/tasks/${encodeURIComponent(code)}`);
    state.task = task;
    state.no = no;
    state.name = name;
    $('#task-title').textContent = task.title;
    $('#task-meta').textContent = `${task.subject || '未标注学科'} · 截止 ${fmtTime(task.deadline) || '未设置'} · 提交码 ${task.code}`;
    show('#view-join', false);
    show('#view-submit', true);
    setStep(2);
    await checkScore(true);
  } catch (e) {
    err.textContent = e.message;
    err.style.display = 'block';
  }
}

/* ---------- 2. 选择照片 ---------- */
function bindPhoto() {
  const drop = $('#drop');
  const file = $('#file');

  drop.addEventListener('click', () => file.click());
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
  });
  file.addEventListener('change', () => { if (file.files[0]) setFile(file.files[0]); });
  $('#btn-clear').addEventListener('click', () => { setFile(null); file.value = ''; });
}

function setFile(f) {
  state.file = f;
  if (!f) {
    show('#preview', false);
    show('#drop', true);
    return;
  }
  const url = URLcreate(f);
  $('#preview-img').src = url;
  show('#preview', true);
  show('#drop', false);
}

function URLcreate(file) {
  return window.URL.createObjectURL(file);
}

/* ---------- 3. 提交 ---------- */
async function submit() {
  const btn = $('#btn-submit');
  const hasPhoto = state.mode === 'photo' && state.file;
  const text = $('#text-answer').value.trim();

  if (state.mode === 'photo' && !state.file) return toast('请先选择一张作业照片');
  if (state.mode === 'text' && !text) return toast('请先填写文字作答');

  const fd = new FormData();
  fd.append('student_name', state.name);
  fd.append('student_no', state.no);
  if (hasPhoto) fd.append('photo', state.file, state.file.name);
  if (text) fd.append('text_answer', text);

  btn.disabled = true;
  btn.textContent = '正在质检与批改…';
  try {
    const res = await api(`/api/tasks/${state.task.code}/submit`, { method: 'POST', body: fd });
    state.last = res;
    renderResult(res);
    setStep(3);
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '提交作业';
  }
}

/* ---------- 4. 结果渲染 ---------- */
function qualityCard(q) {
  const color = q.passed ? 'var(--mint)' : 'var(--danger)';
  const deg = Math.round((q.score / 100) * 360);
  return `
    <div class="quality">
      <div class="gauge" style="background:conic-gradient(${color} ${deg}deg, #eef1f7 ${deg}deg)">
        <div class="inner"><span class="num" style="color:${color}">${q.score}</span><span class="lbl">质量分</span></div>
      </div>
      <div style="flex:1;min-width:200px">
        <div class="row" style="gap:6px">
          <b style="font-size:13.5px">照片质量检查</b>
          <span class="tag ${q.passed ? 'green' : 'red'}">${q.passed ? '通过' : '未通过'}（阈值 ${q.threshold}）</span>
        </div>
        ${q.issues.length
          ? `<ul class="issue-list">${q.issues.map((i) => `<li><b>${esc(i.label)}</b>：${esc(i.hint)}</li>`).join('')}</ul>`
          : `<p class="muted" style="margin:6px 0 0">文字清晰、亮度与角度都正常，已进入批改队列。</p>`}
      </div>
    </div>`;
}

function renderResult(res) {
  show('#view-submit', false);
  show('#view-result', true);
  const view = $('#view-result');
  const q = res.quality;

  let banner = '';
  if (res.status === 'unrecognizable') {
    banner = `<div class="banner bad"><span class="b-icon">⚠️</span>
      <div><b>这张照片没法用，请重拍。</b><br>${esc(res.reject_reason)}<br>
      <span class="muted" style="color:inherit">重拍后再提交一次即可，不会计入缺交。</span></div></div>`;
  } else if (res.status === 'low_confidence') {
    banner = `<div class="banner warn"><span class="b-icon">🕓</span>
      <div><b>已提交，个别题目需要老师确认。</b><br>
      系统两次批改在 ${esc(res.conflicts.map((n) => '第' + n + '题').join('、'))} 上结论不一致，
      按规则不硬批，已转给老师复核。</div></div>`;
  } else {
    banner = `<div class="banner ok"><span class="b-icon">✅</span>
      <div><b>提交成功，批改已完成。</b><br>
      照片质量与两次批改结果都一致，成绩已锁定，等老师统一发布后就能查看。</div></div>`;
  }

  view.innerHTML = `
    <div class="card">
      ${banner}
      ${q ? qualityCard(q) : ''}
      <div class="row" style="margin-top:16px">
        ${res.status === 'unrecognizable'
          ? `<button class="btn primary" id="btn-retry">重新拍一张</button>`
          : `<button class="btn soft" id="btn-wait">查看我的成绩</button>`}
        <span class="muted">学号 ${esc(state.no)} · ${esc(state.name)}</span>
      </div>
    </div>
    <p class="muted" style="text-align:center;margin-top:16px">本次提交编号 #${res.id}</p>`;

  if (res.status === 'unrecognizable') {
    $('#btn-retry').addEventListener('click', () => {
      setFile(null);
      show('#view-result', false);
      show('#view-submit', true);
      setStep(2);
    });
  } else {
    $('#btn-wait').addEventListener('click', () => checkScore(false));
  }
}

/* ---------- 5. 我的成绩（只有教师释放后可见） ---------- */
async function checkScore(silent) {
  if (!state.task) return;
  try {
    const data = await api(`/api/tasks/${state.task.code}/my-result?student_no=${encodeURIComponent(state.no)}`);
    if (!data.released) {
      if (silent) return;
      show('#view-submit', false);
      show('#view-result', false);
      show('#view-score', true);
      $('#view-score').innerHTML = `
        <div class="card">
          <div class="banner info"><span class="b-icon">⏳</span>
            <div><b>老师还没有发布成绩。</b><br>
            你已提交 ${data.pending} 份作业，老师在复核完低可信度题目后会统一点「释放结果」。</div></div>
          <button class="btn" onclick="location.reload()">返回</button>
        </div>`;
      setStep(4);
      return;
    }
    renderScore(data);
  } catch (e) {
    if (!silent) toast(e.message);
  }
}

function renderScore(data) {
  show('#view-submit', false);
  show('#view-result', false);
  show('#view-score', true);
  setStep(4);

  const cards = data.submissions.map((s) => {
    const items = s.final_items || [];
    const right = items.filter((i) => i.correct).length;
    const score = items.length ? Math.round((right / items.length) * 100) : 0;
    const rows = items.map((i) => `
      <tr>
        <td>第 ${i.qno} 题</td>
        <td>${esc(i.point || '')}</td>
        <td class="mono">${esc(i.student_answer || '—')}</td>
        <td class="mono muted">${esc(i.correct_answer || '—')}</td>
        <td><span class="tag ${i.correct ? 'green' : 'red'}">${i.correct ? '正确' : '错误'}</span></td>
        <td class="muted">${i.correct ? '' : esc(i.error_type || '')}</td>
      </tr>`).join('');

    return `
      <div class="card">
        <div class="row">
          <div>
            <div class="muted">本次得分</div>
            <div style="font-size:30px;font-weight:800;color:${score >= 60 ? 'var(--mint)' : 'var(--danger)'}">${score}<span style="font-size:14px;color:var(--ink-3)"> / 100</span></div>
          </div>
          <div class="spacer"></div>
          <div class="muted" style="text-align:right">
            答对 ${right} / ${items.length} 题<br>
            ${s.quality_score ? `照片质量分 ${s.quality_score}` : '文字作答'}<br>
            ${s.review_status === 'reviewed' ? '含教师复核' : '自动批改'}
          </div>
        </div>
        <table class="list" style="margin-top:14px">
          <thead><tr><th>题号</th><th>知识点</th><th>我的答案</th><th>参考答案</th><th>判定</th><th>错因</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }).join('');

  $('#view-score').innerHTML = `
    <div class="banner ok" style="margin-bottom:14px"><span class="b-icon">🎉</span>
      <div><b>老师已发布成绩</b><br>下面是你的批改详情，错题的知识点是这次讲评的重点。</div></div>
    ${cards}`;
}

/* ---------- 初始化 ---------- */
document.addEventListener('DOMContentLoaded', () => {
  bindPhoto();

  const code = qs('code');
  if (code) $('#in-code').value = code.toUpperCase();

  $('#btn-join').addEventListener('click', join);
  $('#in-code').addEventListener('keydown', (e) => { if (e.key === 'Enter') join(); });
  $('#in-no').addEventListener('keydown', (e) => { if (e.key === 'Enter') join(); });
  $('#btn-submit').addEventListener('click', submit);

  document.querySelectorAll('.tab[data-mode]').forEach((tab) => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.tab[data-mode]').forEach((t) => t.classList.remove('active'));
      tab.classList.add('active');
      state.mode = tab.dataset.mode;
      show('#pane-photo', state.mode === 'photo');
      show('#pane-text', state.mode === 'text');
    });
  });

  $('#btn-switch').addEventListener('click', () => {
    show('#view-submit', false);
    show('#view-join', true);
    show('#view-result', false);
    show('#view-score', false);
    setStep(1);
  });
});
