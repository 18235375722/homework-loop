"""讲评提纲导出：把聚合结果渲染成一页 A4 可打印 HTML。

用占位符替换而不是 f-string，避免和 CSS 里的 {} 冲突。
"""

import html
from datetime import datetime


def _esc(text) -> str:
    return html.escape(str(text if text is not None else ""))


def render_handout(task: dict, insights: dict) -> str:
    q_blocks = []
    if not insights.get("questions"):
        q_blocks.append('<p class="empty">本次作业暂无明显共性错题。</p>')
    for idx, q in enumerate(insights.get("questions", []), start=1):
        variants = "".join(f"<li>{_esc(v)}</li>" for v in q.get("variants", []))
        involved = "、".join(_esc(s) for s in q.get("students", []))
        q_blocks.append(
            f"""
        <section class="qitem">
          <h3><span class="rank">{idx}</span>第 {q['qno']} 题 · {_esc(q['point'])}
            <span class="rate">错误率 {q['error_rate']}%（{q['wrong_count']}/{q['total']} 人）</span>
          </h3>
          <p class="meta"><b>主要错误类型：</b>{_esc(q['main_error_type'])}　
             <b>涉及学生：</b>{involved}</p>
          <p class="tip"><b>教学提示：</b>{_esc(q['teaching_tip'])}</p>
          <div class="variants"><b>讲评变式题：</b><ol>{variants}</ol></div>
        </section>"""
        )

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")

    tpl = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>讲评提纲 - __TITLE__</title>
<style>
  @page { size: A4; margin: 14mm 14mm; }
  * { box-sizing: border-box; }
  body { font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif;
         color: #1f2430; font-size: 12.5px; line-height: 1.65; margin: 0; padding: 0; }
  header { border-bottom: 2.5px solid #2f5bea; padding-bottom: 8px; margin-bottom: 14px; }
  h1 { font-size: 20px; margin: 0 0 6px; letter-spacing: .5px; }
  .sub { color: #667085; font-size: 11.5px; }
  .summary { display: flex; gap: 22px; margin: 12px 0 18px; }
  .summary div { background: #f4f6fb; border-radius: 6px; padding: 7px 14px; }
  .summary b { color: #2f5bea; font-size: 15px; }
  h2 { font-size: 14px; margin: 20px 0 8px; padding-left: 8px; border-left: 3px solid #2f5bea; }
  .qitem { border: 1px solid #e3e7ef; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px;
           page-break-inside: avoid; }
  .qitem h3 { font-size: 13px; margin: 0 0 6px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .rank { display: inline-flex; width: 18px; height: 18px; border-radius: 50%; background: #2f5bea;
          color: #fff; font-size: 11px; align-items: center; justify-content: center; }
  .rate { margin-left: auto; font-weight: 400; color: #d94f4f; font-size: 11.5px; }
  .meta, .tip, .variants { margin: 4px 0; font-size: 12px; }
  .variants ol { margin: 4px 0 0 18px; padding: 0; }
  .variants li { margin-bottom: 2px; }
  .empty { color: #667085; }
  footer { margin-top: 18px; padding-top: 8px; border-top: 1px dashed #d0d5dd;
           color: #98a2b3; font-size: 10.5px; display: flex; justify-content: space-between; }
  .print-btn { position: fixed; right: 18px; bottom: 18px; padding: 10px 18px; border: 0;
               border-radius: 8px; background: #2f5bea; color: #fff; font-size: 13px; cursor: pointer; }
  @media print { .print-btn { display: none; } }
</style>
</head>
<body>
<header>
  <h1>课堂讲评提纲 · __TITLE__</h1>
  <div class="sub">学科：__SUBJECT__　｜　截止时间：__DEADLINE__　｜　生成时间：__GENERATED__</div>
</header>

<div class="summary">
  <div>统计样本　<b>__SAMPLE__</b> 份</div>
  <div>共性错题　<b>__QCOUNT__</b> 道</div>
  <div>统计口径　<b>直接通过 + 已释放</b></div>
</div>

<h2>共性错题 Top 5</h2>
__BLOCKS__

<footer>
  <span>班级作业拍照初批与弱点提炼工具 · 自动生成</span>
  <span>仅统计直接通过且已释放的作业，人工修正项不计入统计</span>
</footer>
<button class="print-btn" onclick="window.print()">打印 / 存为 PDF</button>
</body>
</html>"""

    return (
        tpl.replace("__TITLE__", _esc(task.get("title", "")))
        .replace("__SUBJECT__", _esc(task.get("subject") or "—"))
        .replace("__DEADLINE__", _esc(task.get("deadline") or "—"))
        .replace("__GENERATED__", generated)
        .replace("__SAMPLE__", str(insights.get("sample_size", 0)))
        .replace("__QCOUNT__", str(len(insights.get("questions", []))))
        .replace("__BLOCKS__", "".join(q_blocks))
    )
