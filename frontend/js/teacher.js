/* 教师端：任务管理 → 三区复核 → 释放 → 共性弱点 → 导出 */

const T = { task: null, subs: [], insights: null, feedbacks: [], tab: 'passed', selected: new Set() };
const $ = (s) => document.querySelector(s);
const show = (id, on) => { $(id).style.display = on ? '' : 'none'; };

/* ================= 任务 ================= */
async function loadTasks() {
  const tasks = await api('/api/tasks');
  const sel = $('#sel-task');
  tasks.forEach((t) => {
    const opt = document.createElement('option');
    opt.value = t.code;
    opt.textContent = `${t.title}（${t.code}）· ${t.stats.total} 份`;
    sel.appendChild(opt);
  });
  return tasks;
}

async function openTask(code) {
  const task = await api(`/api/tasks/${encodeURIComponent(code)}`);
  T.task = task;
  show('#task-panel', true);
  $('#cur-title').textContent = task.title;
  $('#cur-code').textContent = task.code;
  $('#cur-meta').textContent = `${task.subject || '未标注学科'} · 截止 ${fmtTime(task.deadline) || '未设置'} · 共 ${task.question_count} 题`;
  history.replaceState(null, '', `/teacher?code=${task.code}`);
  await refresh();
}

async function refresh() {
  const code = T.task.code;
  const [subs, insights, feedbacks] = await Promise.all([
    api(`/api/tasks/${code}/submissions`),
    api(`/api/tasks/${code}/insights`),
    api(`/api/tasks/${code}/feedbacks`),
  ]);
  T.subs = subs;
  T.insights = insights;
  T.feedbacks = feedbacks;
  renderStats();
  renderPassed();
  renderLow();
  renderUnrec();
  renderAll();
  renderInsights();
  renderFeedback();
}

function renderStats() {
  const s = T.subs;
  $('#st-total').textContent = s.length;
  $('#st-passed').textContent = s.filter((x) => x.status === 'passed').length;
  $('#st-low').textContent = s.filter((x) => x.status === 'low_confidence').length;
  $('#st-unrec').textContent = s.filter((x) => x.status === 'unrecognizable').length;
  $('#c-passed').textContent = s.filter((x) => x.status === 'passed').length;
  $('#c-low').textContent = s.filter((x) => x.status === 'low_confidence').length;
  $('#c-unrec').textContent = s.filter((x) => x.status === 'unrecognizable').length;
  $('#c-all').textContent = s.length;
  $('#c-fb').textContent = T.feedbacks.length;
}

/* ================= 直接通过 ================= */
function renderPassed() {
  const rows = T.subs.filter((s) => s.status === 'passed');
  const box = $('#panel-passed');

  if (!rows.length) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">✅</div>还没有直接通过的作业</div></div>`;
    return;
  }

  box.innerHTML = `
    <div class="card">
      <div class="row" style="margin-bottom:10px">
        <b style="font-size:13.5px">两次批改结论一致，可直接采信</b>
        <div class="spacer"></div>
        <span class="muted" id="sel-count">已选 0 项</span>
        <button class="btn sm primary" id="btn-bulk">批量确认无误</button>
      </div>
      <table class="list">
        <thead><tr>
          <th style="width:34px"><input type="checkbox" id="check-all"></th>
          <th>学生</th><th>学号</th><th>来源</th><th>质量分</th><th>首轮得分</th><th>复核</th><th>释放</th><th></th>
        </tr></thead>
        <tbody>
          ${rows.map((s) => `
            <tr>
              <td><input type="checkbox" class="row-check" data-id="${s.id}"></td>
              <td><span class="avatar">${esc(s.student_name.slice(-1))}</span> ${esc(s.student_name)}</td>
              <td class="mono">${esc(s.student_no)}</td>
              <td>${s.source === 'teacher' ? '<span class="tag">教师代传</span>' : '<span class="tag blue">学生自交</span>'}</td>
              <td>${s.quality_score}</td>
              <td><b>${s.summary.first_pass_score}</b> <span class="muted">/100</span></td>
              <td>${s.review_status === 'reviewed' ? '<span class="tag green">已确认</span>' : '<span class="tag">待确认</span>'}</td>
              <td>${s.released ? '<span class="tag green">已释放</span>' : '<span class="tag amber">未释放</span>'}</td>
              <td><button class="btn sm" data-detail="${s.id}">详情</button></td>
            </tr>`).join('')}
        </tbody>
      </table>
    </div>`;

  $('#check-all').addEventListener('change', (e) => {
    box.querySelectorAll('.row-check').forEach((c) => { c.checked = e.target.checked; });
    syncSelection();
  });
  box.querySelectorAll('.row-check').forEach((c) => c.addEventListener('change', syncSelection));
  $('#btn-bulk').addEventListener('click', bulkConfirm);
}

function syncSelection() {
  T.selected = new Set(
    [...document.querySelectorAll('.row-check')].filter((c) => c.checked).map((c) => Number(c.dataset.id))
  );
  const el = $('#sel-count');
  if (el) el.textContent = `已选 ${T.selected.size} 项`;
}

async function bulkConfirm() {
  if (!T.selected.size) return toast('先勾选要确认的作业');
  const ids = [...T.selected];
  for (const id of ids) {
    await postJSON(`/api/submissions/${id}/review`, { action: 'confirm', corrections: [] });
  }
  toast(`已确认 ${ids.length} 份，等待统一释放`);
  await refresh();
}

/* ================= 低可信度退回 ================= */
function renderLow() {
  const rows = T.subs.filter((s) => s.status === 'low_confidence');
  const box = $('#panel-low');

  if (!rows.length) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">🎯</div>没有需要复核的作业</div></div>`;
    return;
  }

  box.innerHTML = rows.map((s) => {
    const done = s.review_status === 'reviewed';
    const diffs = (s.conflict_detail || []).map((d) => `
      <tr data-row="${d.qno}">
        <td>第 ${d.qno} 题</td>
        <td>${esc(d.point)}</td>
        <td class="mono">${esc(d.ai1_answer)}</td>
        <td><span class="tag ${d.ai1_correct ? 'green' : 'red'}">${d.ai1_correct ? '正确' : '错误'}</span>
            <span class="muted">${d.ai1_conf}</span></td>
        <td><span class="tag ${d.ai2_correct ? 'green' : 'red'}">${d.ai2_correct ? '正确' : '错误'}</span>
            <span class="muted">${d.ai2_conf}</span></td>
        <td class="verdict" data-qno="${d.qno}">
          <button data-val="1" class="${d.ai1_correct ? 'on ok' : ''}">判对</button>
          <button data-val="0" class="${d.ai1_correct ? '' : 'on no'}">判错</button>
        </td>
      </tr>`).join('');

    return `
      <div class="review-card" data-sub="${s.id}">
        <div class="review-head">
          <span class="avatar">${esc(s.student_name.slice(-1))}</span>
          <b>${esc(s.student_name)}</b>
          <span class="muted mono">${esc(s.student_no)}</span>
          <span class="tag amber">${esc(s.reject_reason)}</span>
          ${done ? '<span class="tag green">已复核</span>' : ''}
          <div class="spacer"></div>
          <span class="muted">质量分 ${s.quality_score} · 首轮 ${s.summary.first_pass_score}/100</span>
        </div>

        <div class="review-body">
          <div>
            ${s.image_url
              ? `<img class="shot" src="${s.image_url}" alt="原图">`
              : `<div class="shot" style="display:grid;place-items:center;height:120px;color:var(--ink-3);font-size:12px">文字作答</div>`}
            ${s.text_answer ? `<div class="muted" style="margin-top:6px">${esc(s.text_answer.slice(0, 60))}…</div>` : ''}
          </div>
          <div>
            <div class="muted" style="margin-bottom:6px">两轮批改的分歧点（建议重点看这几题）</div>
            <table class="diff-table">
              <thead><tr><th>题号</th><th>知识点</th><th>识别答案</th><th>第一轮</th><th>第二轮</th><th>我来判定</th></tr></thead>
              <tbody>${diffs}</tbody>
            </table>
            <div class="review-actions">
              <button class="btn sm primary" data-act="confirm">保存复核结果</button>
              <button class="btn sm ghost-danger" data-act="notify">通知学生重拍</button>
              <button class="btn sm" data-act="offline">转线下批改</button>
            </div>
          </div>
        </div>
      </div>`;
  }).join('');

  // 判定按钮切换
  box.querySelectorAll('.verdict').forEach((v) => {
    v.querySelectorAll('button').forEach((btn) => {
      btn.addEventListener('click', () => {
        v.querySelectorAll('button').forEach((b) => b.classList.remove('on', 'ok', 'no'));
        btn.classList.add('on', btn.dataset.val === '1' ? 'ok' : 'no');
      });
    });
  });

  // 卡片动作
  box.querySelectorAll('.review-actions button').forEach((btn) => {
    btn.addEventListener('click', () => handleReviewAction(btn.closest('.review-card'), btn.dataset.act));
  });
}

async function handleReviewAction(card, act) {
  const id = Number(card.dataset.sub);
  if (act === 'confirm') {
    const corrections = [...card.querySelectorAll('.verdict')].map((v) => {
      const on = v.querySelector('button.on');
      return { qno: Number(v.dataset.qno), teacher_correct: on && on.dataset.val === '1' };
    });
    await postJSON(`/api/submissions/${id}/review`, { action: 'confirm', corrections });
    toast('复核已保存，点击「释放结果」后学生可见');
  } else if (act === 'notify') {
    if (!confirm('通知该学生重拍？此条将移入「不可识别退回」。')) return;
    await postJSON(`/api/submissions/${id}/review`, { action: 'notify', corrections: [] });
    toast('已标记为通知重拍');
  } else {
    if (!confirm('转线下批改？此条不计入班级统计。')) return;
    await postJSON(`/api/submissions/${id}/review`, { action: 'offline', corrections: [] });
    toast('已转线下');
  }
  await refresh();
}

/* ================= 不可识别退回 ================= */
function renderUnrec() {
  const rows = T.subs.filter((s) => s.status === 'unrecognizable');
  const box = $('#panel-unrec');
  if (!rows.length) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">🖼️</div>没有不可识别的作业</div></div>`;
    return;
  }

  box.innerHTML = `<div class="card">` + rows.map((s) => `
    <div class="review-card" data-sub="${s.id}">
      <div class="review-head">
        <span class="avatar">${esc(s.student_name.slice(-1))}</span>
        <b>${esc(s.student_name)}</b>
        <span class="muted mono">${esc(s.student_no)}</span>
        ${s.source === 'teacher' ? '<span class="tag">教师代传</span>' : ''}
        <div class="spacer"></div>
        <span class="tag red">质量分 ${s.quality_score}</span>
      </div>
      <div class="review-body">
        <div>
          ${s.image_url ? `<img class="shot" src="${s.image_url}" alt="原图">` : '<div class="muted">无图片</div>'}
        </div>
        <div>
          <div class="banner bad" style="margin-bottom:10px"><span class="b-icon">⚠️</span>
            <div>${esc(s.reject_reason)}</div></div>
          <div class="row" style="gap:6px">
            ${(s.quality_issues || []).map((i) => `<span class="tag red">${esc(i.label)}</span>`).join('')}
          </div>
          <div class="review-actions">
            <button class="btn sm primary" data-act="notify">通知学生重拍</button>
            <button class="btn sm" data-act="offline">转线下</button>
          </div>
        </div>
      </div>
    </div>`).join('') + `</div>`;

  box.querySelectorAll('.review-actions button').forEach((btn) => {
    btn.addEventListener('click', () => handleReviewAction(btn.closest('.review-card'), btn.dataset.act));
  });
}

/* ================= 全部名单 ================= */
function renderAll() {
  const box = $('#panel-all');
  if (!T.subs.length) {
    box.innerHTML = `<div class="card"><div class="empty">还没有人提交</div></div>`;
    return;
  }
  box.innerHTML = `
    <div class="card">
      <table class="list">
        <thead><tr><th>#</th><th>学生</th><th>学号</th><th>来源</th><th>质量分</th><th>状态</th><th>复核</th><th>释放</th><th>提交时间</th><th></th></tr></thead>
        <tbody>
        ${T.subs.map((s) => {
          const m = STATUS_META[s.status] || { label: s.status, cls: '' };
          return `<tr>
            <td class="muted">${s.id}</td>
            <td>${esc(s.student_name)}</td>
            <td class="mono">${esc(s.student_no)}</td>
            <td>${s.source === 'teacher' ? '代传' : '自交'}</td>
            <td>${s.quality_score}</td>
            <td><span class="tag ${m.cls}">${m.label}</span></td>
            <td>${s.review_status === 'reviewed' ? '已复核' : '—'}</td>
            <td>${s.released ? '<span class="tag green">是</span>' : '否'}</td>
            <td class="muted">${esc(fmtTime(s.created_at))}</td>
            <td><button class="btn sm" data-detail="${s.id}">详情</button></td>
          </tr>`;
        }).join('')}
        </tbody>
      </table>
    </div>`;
}

/* ================= 共性弱点 ================= */
function renderInsights() {
  const box = $('#panel-insights');
  const d = T.insights || { questions: [], sample_size: 0 };

  if (!d.sample_size) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">📊</div>
      还没有可统计的数据<br><span class="muted">只有「直接通过」且已释放的作业才计入班级统计</span></div></div>`;
    return;
  }

  if (!d.questions.length) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">🎉</div>${esc(d.note)}</div></div>`;
    return;
  }

  box.innerHTML = `
    <div class="card" style="margin-bottom:14px">
      <div class="row">
        <div><b style="font-size:13.5px">统计口径</b>
          <div class="muted">样本 ${d.sample_size} 份 · 仅含直接通过 + 已释放 · 被人工修正的作业不计入</div></div>
        <div class="spacer"></div>
        <button class="btn sm" id="btn-export2">导出讲评提纲</button>
      </div>
    </div>
    ${d.questions.map((q, i) => `
      <div class="weak">
        <div class="weak-head">
          <span class="rank-badge">${i + 1}</span>
          <b>第 ${q.qno} 题 · ${esc(q.point)}</b>
          <span class="tag ${q.error_rate >= 50 ? 'red' : 'amber'}">错误率 ${q.error_rate}%</span>
          <span class="tag">${esc(q.main_error_type)}</span>
          <div class="spacer"></div>
          <span class="muted">${q.wrong_count} / ${q.total} 人出错</span>
        </div>
        <div class="bar"><i class="${q.error_rate >= 50 ? 'hot' : ''}" style="width:${Math.min(100, q.error_rate)}%"></i></div>
        <div class="muted">涉及：${esc(q.students.join('、'))}${q.involved > q.students.length ? ' 等' : ''}</div>
        <h4>讲评变式题</h4>
        <ol>${q.variants.map((v) => `<li>${esc(v)}</li>`).join('')}</ol>
        <h4>教学提示</h4>
        <div class="hint-box">${esc(q.teaching_tip)}</div>
      </div>`).join('')}`;

  const b2 = $('#btn-export2');
  if (b2) b2.addEventListener('click', exportHandout);
}

/* ================= 校准记录 ================= */
function renderFeedback() {
  const box = $('#panel-feedback');
  if (!T.feedbacks.length) {
    box.innerHTML = `<div class="card"><div class="empty"><div class="big">🛠️</div>
      还没有人工修正记录<br><span class="muted">教师在低可信度区每改一道题，这里就会留一条，用来校准阈值和提示词</span></div></div>`;
    return;
  }
  box.innerHTML = `
    <div class="card">
      <p class="muted" style="margin:0 0 12px">每条记录都是一次「AI 判错、老师改对」的样本，积累多了可以拿来调整阈值或优化提示词。</p>
      <table class="list">
        <thead><tr><th>时间</th><th>学生</th><th>题号</th><th>第一轮</th><th>第二轮</th><th>教师终判</th><th>结论</th></tr></thead>
        <tbody>
        ${T.feedbacks.map((f) => `<tr>
          <td class="muted">${esc(fmtTime(f.created_at))}</td>
          <td>${esc(f.student_name)} <span class="muted mono">${esc(f.student_no)}</span></td>
          <td>第 ${f.question_no} 题</td>
          <td>${esc(f.ai1_verdict)}</td>
          <td>${esc(f.ai2_verdict)}</td>
          <td><b>${esc(f.teacher_verdict)}</b></td>
          <td><span class="tag ${f.ai1_verdict !== f.teacher_verdict ? 'red' : ''}">
            ${f.ai1_verdict !== f.teacher_verdict ? '第一轮与教师不一致' : '第一轮一致'}</span></td>
        </tr>`).join('')}
        </tbody>
      </table>
    </div>`;
}

/* ================= 详情弹层 ================= */
async function openDetail(id) {
  const s = await api(`/api/submissions/${id}`);
  const g1 = (s.grade1 && s.grade1.items) || [];
  const g2 = (s.grade2 && s.grade2.items) || [];
  const m2 = Object.fromEntries(g2.map((i) => [i.qno, i]));

  $('#modal-title').textContent = `${s.student_name}（${s.student_no}）的批改详情`;
  $('#modal-body').innerHTML = `
    <p class="muted">质量分 ${s.quality_score} · 状态 ${s.status} · ${s.reject_reason || '无退回原因'}</p>
    <table class="list">
      <thead><tr><th>题号</th><th>知识点</th><th>学生答案</th><th>参考答案</th><th>第一轮</th><th>第二轮</th><th>置信度</th></tr></thead>
      <tbody>
      ${g1.map((i) => {
        const b = m2[i.qno] || {};
        const conflict = b.correct !== undefined && !!b.correct !== !!i.correct;
        return `<tr ${conflict ? 'style="background:#fff8ec"' : ''}>
          <td>${i.qno}</td><td>${esc(i.point)}</td>
          <td class="mono">${esc(i.student_answer)}</td>
          <td class="mono muted">${esc(i.correct_answer)}</td>
          <td><span class="tag ${i.correct ? 'green' : 'red'}">${i.correct ? '对' : '错'}</span></td>
          <td><span class="tag ${b.correct ? 'green' : 'red'}">${b.correct ? '对' : '错'}</span></td>
          <td class="muted">${i.item_conf}${conflict ? ' ⚠️' : ''}</td>
        </tr>`;
      }).join('')}
      </tbody>
    </table>
    ${s.final_items && s.final_items.length ? `<p class="muted" style="margin-top:10px">最终结果：答对 ${s.final_items.filter((i) => i.correct).length} / ${s.final_items.length} 题</p>` : ''}`;
  $('#modal').classList.add('show');
}

/* ================= 顶部动作 ================= */
async function createTask() {
  const title = $('#in-title').value.trim();
  if (!title) return toast('请填写任务标题');
  const payload = {
    title,
    subject: $('#in-subject').value.trim(),
    deadline: $('#in-deadline').value,
  };
  const res = await postJSON('/api/tasks', payload);
  toast(`任务已创建，提交码 ${res.code}`);
  await loadTasks();
  await openTask(res.code);
  $('#sel-task').value = res.code;
}

async function releaseAll() {
  if (!confirm('释放后学生即可看到分数与批改详情，确认释放？')) return;
  const res = await api(`/api/tasks/${T.task.code}/release`, { method: 'POST' });
  toast(`已释放 ${res.released} 份结果`);
  await refresh();
}

async function batchUpload(files) {
  if (!files.length) return;
  const fd = new FormData();
  const manifest = [];
  [...files].forEach((f) => {
    const base = f.name.replace(/\.[^.]+$/, '');
    const m = base.split(/[_\-\s]+/);
    manifest.push(m.length >= 2 ? { no: m[0], name: m[1] } : { no: '', name: '' });
    fd.append('photos', f, f.name);
  });
  fd.append('manifest', JSON.stringify(manifest));

  $('#batch-hint').textContent = `正在代传 ${files.length} 张…`;
  const res = await api(`/api/tasks/${T.task.code}/teacher-upload`, { method: 'POST', body: fd });
  const low = res.results.filter((r) => r.status !== 'passed').length;
  $('#batch-hint').textContent = `已代传 ${res.count} 张，其中 ${low} 张需要人工处理（质量不达标或批改矛盾）`;
  await refresh();
}

function exportHandout() {
  window.open(`/api/tasks/${T.task.code}/handout`, '_blank');
}

/* ================= 初始化 ================= */
document.addEventListener('DOMContentLoaded', async () => {
  await loadTasks();
  const code = qs('code');
  if (code) {
    try { await openTask(code); } catch (e) { toast(e.message); }
  } else {
    const tasks = await api('/api/tasks');
    if (tasks.length) await openTask(tasks[0].code);
  }

  $('#btn-create').addEventListener('click', () => createTask().catch((e) => toast(e.message)));
  $('#btn-goto').addEventListener('click', () => {
    const v = $('#sel-task').value;
    if (!v) return toast('先选一个任务');
    openTask(v).catch((e) => toast(e.message));
  });
  $('#btn-release').addEventListener('click', () => releaseAll().catch((e) => toast(e.message)));
  $('#btn-export').addEventListener('click', exportHandout);
  $('#btn-copy-link').addEventListener('click', () => {
    const url = `${location.origin}/student?code=${T.task.code}`;
    copyText(url).then(() => toast('学生入口已复制，发到班级群即可'));
  });

  $('#btn-batch').addEventListener('click', () => $('#batch-files').click());
  $('#batch-files').addEventListener('change', (e) => {
    batchUpload(e.target.files).catch((err) => toast(err.message));
    e.target.value = '';
  });

  // Tab 切换
  document.querySelectorAll('.tab[data-tab]').forEach((tab) => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.tab[data-tab]').forEach((t) => t.classList.remove('active'));
      tab.classList.add('active');
      T.tab = tab.dataset.tab;
      ['passed', 'low', 'unrec', 'all', 'insights', 'feedback'].forEach((k) => {
        const p = document.getElementById('panel-' + k);
        if (p) p.style.display = k === T.tab ? '' : 'none';
      });
    });
  });

  // 详情按钮（事件委托）
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-detail]');
    if (btn) openDetail(btn.dataset.detail).catch((err) => toast(err.message));
  });
  $('#modal-close').addEventListener('click', () => $('#modal').classList.remove('show'));
  $('#modal').addEventListener('click', (e) => { if (e.target.id === 'modal') $('#modal').classList.remove('show'); });
});
