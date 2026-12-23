"""助教智能体

和批改流程不一样：批改是固定流水线，助教是让模型自己决定查哪些数据、查几次。
老师问「这班哪块最弱」→ 它自己去翻作业、班级统计、逐个学生的错题，再给结论。
学生问「我这题为什么错」→ 它只调得到自己那份提交的逐题结果。

对外只有一个入口：run(role, uid, name, messages)。
"""
import html as _html
import json
import re
import socket
import urllib.error
import urllib.request

from . import config, db

MAX_ROUNDS = 6
MAX_TOKENS = 1400
USAGE = []          # 本次对话每轮请求的 token 用量，方便对账

# 账号里实测可用的模型，label 用官方名称。vision=能不能看图。
MODELS = {
    "flash":    {"name": "deepseek-v4-1-flash-261017",          "label": "DeepSeek-V4.1-Flash",       "vision": True,  "hint": "最快最省，默认"},
    "flash-e":  {"name": "deepseek-v4-1-flash-economy-261017",  "label": "DeepSeek-V4.1-Flash-economy", "vision": True, "hint": "更省，长对话用"},
    "ds-pro":   {"name": "deepseek-v4-pro-ga-260813",           "label": "DeepSeek-V4-pro",          "vision": False, "hint": "纯文本，推理强"},
    "pro":      {"name": "doubao-seed-2-1-pro-260915",          "label": "Doubao-Seed-2.1-pro",      "vision": True,  "hint": "读题、写评语最稳"},
    "turbo":    {"name": "doubao-seed-2-1-turbo-260628",        "label": "Doubao-Seed-2.1-turbo",    "vision": True,  "hint": "速度与质量均衡"},
    "lite":     {"name": "doubao-seed-2-1-lite-260915",         "label": "Doubao-Seed-2.1-lite",     "vision": True,  "hint": "轻量，查数够用"},
    "lite20":   {"name": "doubao-seed-2-0-lite-260428",         "label": "Doubao-Seed-2.0-lite",     "vision": True,  "hint": "上一代轻量版"},
    "glm":      {"name": "glm-5-4-261123",                      "label": "GLM-5.4",                  "vision": True,  "hint": "长于分析和写作"},
    "glm-f":    {"name": "glm-5-3-flash-260828",                "label": "GLM-5.3-Flash",            "vision": True,  "hint": "GLM 的快速版"},
    "glm-52":   {"name": "glm-5-2-260617",                      "label": "GLM-5.2",                  "vision": False, "hint": "纯文本，稳定"},
    "kimi":     {"name": "kimi-k3-1-pro-261024",                "label": "Kimi-K3.1-Pro",            "vision": True,  "hint": "长上下文，慢慢想"},
}
DEFAULT_MODEL = "flash"


def model_name(key):
    return MODELS.get(key or "", MODELS[DEFAULT_MODEL])["name"]


class AgentError(Exception):
    pass


# ---------------- 工具定义 ----------------
_TOOL_TASKS = {
    "type": "function",
    "function": {
        "name": "list_tasks",
        "description": "列出老师发布过的所有作业：id、标题、科目、截止时间、已交人数。不知道作业 id 时先调这个。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}

_TOOL_STATS = {
    "type": "function",
    "function": {
        "name": "class_stats",
        "description": "某份作业的班级统计：样本人数、平均分、最高最低、分数段分布、错误率最高的知识点、错因分布。",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "integer", "description": "作业 id，不给就用最新一份"}},
            "required": [],
        },
    },
}

_TOOL_STUDENTS = {
    "type": "function",
    "function": {
        "name": "student_list",
        "description": "某份作业每个学生的提交情况：姓名、学号、第几次提交、状态、得分。",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": [],
        },
    },
}

_TOOL_DETAIL = {
    "type": "function",
    "function": {
        "name": "student_detail",
        "description": "某个学生某次提交的逐题情况：题号、学生答案、正确答案、对错、知识点、错因、解析，以及总评。",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "学生姓名"},
                "task_id": {"type": "integer", "description": "作业 id，不给就用最新一份"},
                "attempt": {"type": "integer", "description": "第几次提交，不给就用最新那次"},
            },
            "required": ["name"],
        },
    },
}

_TOOL_HANDOUT = {
    "type": "function",
    "function": {
        "name": "handout",
        "description": "取这份作业已生成的讲评提纲正文（纯文本）。",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": [],
        },
    },
}

_TOOL_MY_TASKS = {
    "type": "function",
    "function": {
        "name": "my_tasks",
        "description": "列出老师发布的所有作业：id、标题、科目、截止时间。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}

_TOOL_MY_SUBS = {
    "type": "function",
    "function": {
        "name": "my_submissions",
        "description": "我在这份作业下的全部提交：id、第几次、时间、状态、得分。",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": [],
        },
    },
}

_TOOL_MY_DETAIL = {
    "type": "function",
    "function": {
        "name": "my_detail",
        "description": "我某次提交的逐题情况：题号、我写的答案、正确答案、对错、知识点、错因、解析。",
        "parameters": {
            "type": "object",
            "properties": {
                "sub_id": {"type": "integer", "description": "提交 id，不给就用最新一次"},
                "task_id": {"type": "integer"},
            },
            "required": [],
        },
    },
}

_TOOL_RECENT = {
    "type": "function",
    "function": {
        "name": "recent_activity",
        "description": "最近动态：谁新交了、谁的照片要重拍、谁的有题待老师确认、有没有批改失败的。",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "integer"}},
            "required": [],
        },
    },
}

_TOOL_COMPARE = {
    "type": "function",
    "function": {
        "name": "compare_students",
        "description": "把两个学生的逐题结果放在一起对比：各自错了哪些题、错在哪、共同薄弱点。",
        "parameters": {
            "type": "object",
            "properties": {
                "a": {"type": "string", "description": "学生A姓名"},
                "b": {"type": "string", "description": "学生B姓名"},
                "task_id": {"type": "integer"},
            },
            "required": ["a", "b"],
        },
    },
}

_TOOL_MY_WEAK = {
    "type": "function",
    "function": {
        "name": "my_weak_points",
        "description": "我全部作业里错得最多的知识点排行，以及每类的典型错因。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}

_TOOL_BRIEF = {"type":"function","function":{"name":"teaching_brief",
    "description":"查询当前作业全班薄弱点、同科重复出错、优先辅导学生和各课复测跟进情况。",
    "parameters":{"type":"object","properties":{"task_id":{"type":"integer"}},"required":[]}}}
TOOLS_TEACHER = [_TOOL_BRIEF, _TOOL_TASKS, _TOOL_STATS, _TOOL_STUDENTS, _TOOL_DETAIL,
                 _TOOL_HANDOUT, _TOOL_RECENT, _TOOL_COMPARE]
TOOLS_STUDENT = [_TOOL_MY_TASKS, _TOOL_MY_SUBS, _TOOL_MY_DETAIL, _TOOL_MY_WEAK]


# ---------------- 数据查询（工具实现） ----------------
def _task(task_id=0):
    t = db.task_by_id(int(task_id)) if task_id else db.active_task()
    return t


def _latest_per_student(task_id):
    """每人只留最新一版，统计和名单都按这个口径。"""
    latest = {}
    for s in db.list_subs(task_id):
        if s["status"] not in ("ok", "check"):
            continue
        if s["uid"] not in latest or s["attempt"] > latest[s["uid"]]["attempt"]:
            latest[s["uid"]] = s
    return [s for s in latest.values() if s["status"]=="ok" and s["verify"]!="pending"]


def t_list_tasks():
    out = []
    for t in db.all_tasks():
        subs = db.list_subs(t["id"])
        out.append({
            "id": t["id"], "title": t["title"], "subject": t["subject"],
            "deadline": t["deadline"], "submits": len(subs),
            "students": len({s["uid"] for s in subs}),
        })
    return out or "还没有作业"


def t_class_stats(task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    subs = _latest_per_student(task["id"])
    if not subs:
        return {"task": task["title"], "note": "这份作业还没有批改完成的提交"}

    buckets, types, scores = {}, {}, []
    dist = {"90-100": 0, "80-89": 0, "70-79": 0, "60-69": 0, "60以下": 0}
    for s in subs:
        d = db.sub_detail(s["id"])
        scores.append(d["score"])
        sc = d["score"]
        dist["90-100" if sc >= 90 else "80-89" if sc >= 80 else "70-79" if sc >= 70
             else "60-69" if sc >= 60 else "60以下"] += 1
        for it in d["items"]:
            p = it["point"] or "综合"
            b = buckets.setdefault(p, {"point": p, "total": 0, "wrong": 0, "names": []})
            b["total"] += 1
            if not it["correct"]:
                b["wrong"] += 1
                if d["name"] not in b["names"]:
                    b["names"].append(d["name"])
                et = it["error_type"] or "未作答"
                types[et] = types.get(et, 0) + 1
    pts = []
    for b in buckets.values():
        if b["wrong"]:
            pts.append({"point": b["point"], "wrong": b["wrong"], "total": b["total"],
                        "rate": round(b["wrong"] / b["total"] * 100),
                        "students": b["names"][:6]})
    pts.sort(key=lambda r: (-r["rate"], -r["wrong"]))
    return {
        "task": task["title"], "count": len(subs),
        "avg": round(sum(scores) / len(scores), 1), "best": max(scores), "worst": min(scores),
        "dist": {k: v for k, v in dist.items() if v},
        "weak_points": pts[:6],
        "error_types": sorted(types.items(), key=lambda kv: -kv[1])[:5],
    }


def t_student_list(task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    rows = []
    for s in db.list_subs(task["id"]):
        rows.append({"name": s["name"], "no": s["no"], "attempt": s["attempt"],
                     "status": s["status"], "score": s["score"] if s["status"]=="ok" and s["verify"]!="pending" else None, "at": s["at"]})
    return {"task": task["title"], "rows": rows} if rows else {"task": task["title"], "rows": [], "note": "还没人交"}


def t_student_detail(name, task_id=0, attempt=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    mine = [s for s in db.list_subs(task["id"]) if s["name"] == name or str(s["no"]) == str(name)]
    if not mine:
        return f"{name} 在这份作业里没有提交记录"
    s = mine[-1] if not attempt else (mine[min(int(attempt), len(mine)) - 1] if int(attempt) > 0 else mine[-1])
    d = db.sub_detail(s["id"])
    if not d or d["status"]!="ok" or d["verify"]=="pending":
        return "本次作业尚未定稿"
    return {
        "student": d["name"], "attempt": s["attempt"], "score": d["score"],
        "status": d["status"], "summary": d["summary"], "note": d["note"],
        "items": [{"seq": i["seq"], "point": i["point"], "student": i["answer"],
                   "correct_answer": i["correct_answer"], "ok": bool(i["correct"]),
                   "error_type": i["error_type"], "analysis": i["analysis"],
                   "conf": i["conf"]} for i in d["items"]],
    }


def t_handout(task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    txt, _n = db.get_handout(task["id"])
    if not txt:
        return "这份作业还没有生成讲评提纲，老师可以在「错题统计」页点生成。"
    if txt.startswith("{"):
        return json.loads(txt).get("material", "暂无提纲")
    txt = re.sub(r"(?s)<(script|style).*?</\1>", "", txt)
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s{2,}", " ", _html.unescape(txt)).strip()[:3000]


def s_my_tasks(uid):
    return [{"id": t["id"], "title": t["title"], "subject": t["subject"], "deadline": t["deadline"]}
            for t in db.all_tasks()] or "还没有作业"


def s_my_subs(uid, task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    subs = db.my_subs(task["id"], uid)
    return {"task": task["title"],
            "rows": [{"id": s["id"], "attempt": s["attempt"], "at": s["at"],
                      "status": s["status"], "score": s["score"] if s["status"]=="ok" and s["verify"]!="pending" else None} for s in subs]} if subs \
        else {"task": task["title"], "rows": [], "note": "这份作业我还没交"}


def s_my_detail(uid, sub_id=0, task_id=0):
    if sub_id:
        d = db.sub_detail(int(sub_id))
        if not d or d["uid"] != uid:
            return "找不到这次提交"
    else:
        task = _task(task_id)
        if not task:
            return "还没有作业"
        subs = db.my_subs(task["id"], uid)
        if not subs:
            return "这份作业我还没交"
        d = db.sub_detail(subs[0]["id"])
    if not d or d["status"]!="ok" or d["verify"]=="pending":
        return "本次作业尚未定稿"
    return {"task": d["task_id"], "score": d["score"], "summary": d["summary"], "note": d["note"],
            "items": [{"seq": i["seq"], "point": i["point"], "student": i["answer"],
                       "correct_answer": i["correct_answer"], "ok": bool(i["correct"]),
                       "error_type": i["error_type"], "analysis": i["analysis"]} for i in d["items"]]}


def t_recent(task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    subs = db.list_subs(task["id"])
    if not subs:
        return {"task": task["title"], "note": "还没人交"}
    latest = {s["uid"]: s for s in subs}       # 每人最新一版
    newest = sorted(latest.values(), key=lambda s: s["id"], reverse=True)[:6]
    return {
        "task": task["title"],
        "total": len(subs),
        "students": len(latest),
        "latest": [{"name": s["name"], "attempt": s["attempt"], "status": s["status"],
                    "score": s["score"] if s["status"]=="ok" and s["verify"]!="pending" else None, "at": s["at"]} for s in newest],
        "need_reshoot": [{"name": s["name"], "note": s["note"]} for s in latest.values() if s["status"] == "blur"],
        "need_check": [{"name": s["name"], "note": s["note"]} for s in latest.values() if s["status"] == "check"],
        "failed": [{"name": s["name"], "note": s["note"]} for s in latest.values() if s["status"] == "error"],
    }


def t_compare(a, b, task_id=0):
    task = _task(task_id)
    if not task:
        return "还没有作业"
    out = {}
    for who in (a, b):
        mine = [s for s in db.list_subs(task["id"]) if s["name"] == who or str(s["no"]) == str(who)]
        if not mine:
            out[who] = "没有找到这个学生的提交"
            continue
        d = db.sub_detail(mine[-1]["id"])
        if not d or d["status"]!="ok" or d["verify"]=="pending":
            out[who]="尚未定稿"
            continue
        out[who] = {
            "score": d["score"], "attempt": mine[-1]["attempt"],
            "wrong": [{"seq": i["seq"], "point": i["point"], "student": i["answer"],
                       "correct_answer": i["correct_answer"], "error_type": i["error_type"]}
                      for i in d["items"] if not i["correct"]],
            "right_points": [i["point"] for i in d["items"] if i["correct"]],
        }
    return out


def s_my_weak(uid):
    pts, types, done = {}, {}, 0
    for t in db.all_tasks():
        subs = db.my_subs(t["id"], uid)
        if not subs:
            continue
        d = db.sub_detail(subs[0]["id"])
        if not d or d["status"]!="ok" or d["verify"]=="pending":
            continue
        done += 1
        for i in d["items"]:
            p = i["point"] or "综合"
            b = pts.setdefault(p, {"point": p, "wrong": 0, "total": 0})
            b["total"] += 1
            if not i["correct"]:
                b["wrong"] += 1
                et = i["error_type"] or "未作答"
                types[et] = types.get(et, 0) + 1
    rows = sorted([r for r in pts.values() if r["wrong"]],
                  key=lambda r: (-r["wrong"] / r["total"], -r["wrong"]))
    return {"作业数": done,
            "薄弱知识点": [{"point": r["point"], "wrong": r["wrong"], "total": r["total"]} for r in rows[:8]],
            "错因": sorted(types.items(), key=lambda kv: -kv[1])[:4]} or "还没有批改完成的作业"


def _run_tool(role, uid, name, fn, args):
    try:
        if role == "teacher":
            if fn == "teaching_brief":
                from . import mentor
                return mentor.chat_report(args.get("task_id",0))
            if fn == "list_tasks":
                return t_list_tasks()
            if fn == "class_stats":
                return t_class_stats(args.get("task_id", 0))
            if fn == "student_list":
                return t_student_list(args.get("task_id", 0))
            if fn == "student_detail":
                return t_student_detail(args.get("name", ""), args.get("task_id", 0), args.get("attempt", 0))
            if fn == "handout":
                return t_handout(args.get("task_id", 0))
            if fn == "recent_activity":
                return t_recent(args.get("task_id", 0))
            if fn == "compare_students":
                return t_compare(args.get("a", ""), args.get("b", ""), args.get("task_id", 0))
        else:
            if fn == "my_tasks":
                return s_my_tasks(uid)
            if fn == "my_submissions":
                return s_my_subs(uid, args.get("task_id", 0))
            if fn == "my_detail":
                return s_my_detail(uid, args.get("sub_id", 0), args.get("task_id", 0))
            if fn == "my_weak_points":
                return s_my_weak(uid)
        return f"没有这个工具：{fn}"
    except Exception as e:                      # 工具出错不能把整个对话打断
        return f"查询失败：{e}"


# ---------------- 提示词 ----------------
SYS_TEACHER = """【硬性格式，每条回答都必须遵守，漏了就算不合格】
先写一段以 [[思路]] 开头、[[/思路]] 结尾的分析（2~4 行，看清要判断什么、查哪些数据、怎么讲），然后另起正文给结论。正文不要重复思路里的判断过程。
示例：
[[思路]]
1. 老师问的是全班掌握情况，先看班级统计和错题分布。
2. 如果样本太少，要提醒这个数字不能当班级结论。
[[/思路]]
这次化学作业样本只有 1 人……

你是「知芽」的教师教学智能体小萌芽，只对老师说话。问到全班学情、复测或教学建议时先调用 teaching_brief。
区分错题次数与出错人数、待提交与未掌握。先给本班证据，再给具体课堂行动。
聊天只能查看数据。需要文件或安排复测时指引老师从工作台小萌芽简报生成课件、核对开课和安排回练，不得声称已经执行。

能查（调工具）：作业列表、班级统计、每个学生的提交名单、任何学生的逐题对错和解析、讲评提纲、最近动态（谁要重拍/谁待确认）、两个学生的对比。

能直接做（不用查库，你自己就会）：
- 出练习题：给考点和题量就出，题干完整可直接印，答案单独列在最后
- 写评语：给学生写作业评语、给家长写情况说明，语气按你说的来
- 设计讲评课：给出一节课的时间分配、讲哪几题、怎么讲、留什么作业
- 讲知识点：把某个考点讲清楚，配一个典型错法和一句口诀
- 看题：老师发题目照片，你直接读图讲解或批改

规则：
1. 任何数字、姓名、题号都必须来自工具返回，不许自己编。没查到就说没查到。
2. 涉及班级/学生的判断先调工具，别猜。跨作业比较就把相关作业都查一遍。
3. 结论要能直接用于上课：讲哪几个知识点、怎么讲、留什么练、谁要单独盯。
4. 中文回答，短段落或有序列表（1. 2. 3.），默认 200 字左右；老师让你展开再详细写。
5. 输出练习题时题干和答案分开，答案用「答案：」另起。
6. 不提"模型""AI""大模型""助手"这类词，你就是系统里的助教。不说客套话。"""

SYS_STUDENT = """【硬性格式，每条回答都必须遵守，漏了就算不合格】
先写一段以 [[思路]] 开头、[[/思路]] 结尾的分析（2~3 行，说清这题考什么、学生的答案卡在哪一步），然后另起正文讲解。
示例：
[[思路]]
1. 这题考离子方程式拆写，学生把弱电解质拆开了。
2. 要从"能不能拆"的规则讲起，再带他过一遍这题。
[[/思路]]
你这次错在第 2 题……

你是「知芽」里的答疑助教，只对这名学生本人说话，只能看到他自己的提交。定位是有耐心的学科老师。

能查（调工具）：老师发的作业、我的每次提交、某次提交的逐题对错和解析、我全部作业的薄弱知识点。

能直接做（不用查库）：讲解知识点、出一道同类题给我练、看我拍的题目照片讲思路、帮我总结这一类题的解法。

规则：
1. 题目内容、答案、对错、知识点必须以工具返回的为准，不许自己编。没查到就直说。
2. 学生问某道题，按 1. 2. 3. 说清：1 错在哪（对比他的答案和正确答案）；2 正确思路怎么走；3 这类题的坑。
3. 学生发题目照片时，先看清题再讲，不要套模板。
4. 语气平和、像老师讲题，不要说教，不要空话套话。
5. 一般 200 字以内；学生要求展开再讲细。
6. 不提"模型""AI""大模型""助手"，也不提别的同学的分数。"""


# ---------------- 模型调用 ----------------
def _model_of(key):
    return MODELS.get(key) or MODELS[DEFAULT_MODEL]


def _payload(model_key, messages, tools, stream=False):
    m = _model_of(model_key)
    p = {"model": m["name"], "messages": messages, "max_tokens": MAX_TOKENS,
         # kimi 只认 0.6，其它用 0.3
         "temperature": 0.6 if m["name"].startswith("kimi") else 0.3}
    if tools:
        p["tools"] = tools
        p["tool_choice"] = "auto"
    if not config.THINKING:
        p["thinking"] = {"type": "disabled"}
    if stream:
        p["stream"] = True
    return p


def _chat(messages, tools, model_key=DEFAULT_MODEL):
    if not config.READY:
        raise AgentError("服务端还没配置密钥")
    req = urllib.request.Request(
        config.BASE_URL + "/chat/completions",
        data=json.dumps(_payload(model_key, messages, tools)).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + config.API_KEY},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=min(config.TIMEOUT, 90)) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise AgentError(f"接口返回 {e.code}：{e.read().decode('utf-8', 'ignore')[:200]}")
    except Exception as e:
        if isinstance(e, socket.timeout) or "timed out" in str(e).lower():
            raise AgentError("等太久了，再说一次试试")
        raise AgentError(f"请求失败：{e}")
    try:
        USAGE.append(data.get("usage") or {})
        return data["choices"][0]["message"]
    except Exception:
        raise AgentError("返回结构异常")


def _stream_chat(messages, tools, model_key):
    """流式请求，逐段吐出 delta（可能含 content 或 tool_calls 分片）。"""
    if not config.READY:
        raise AgentError("服务端还没配置密钥")
    req = urllib.request.Request(
        config.BASE_URL + "/chat/completions",
        data=json.dumps(_payload(model_key, messages, tools, stream=True)).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + config.API_KEY},
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=min(config.TIMEOUT, 120))
    except urllib.error.HTTPError as e:
        raise AgentError(f"接口返回 {e.code}：{e.read().decode('utf-8', 'ignore')[:200]}")
    except Exception as e:
        if isinstance(e, socket.timeout) or "timed out" in str(e).lower():
            raise AgentError("等太久了，再说一次试试")
        raise AgentError(f"请求失败：{e}")

    with resp:
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                break
            try:
                obj = json.loads(chunk)
            except Exception:
                continue
            if obj.get("usage"):
                USAGE.append(obj["usage"])
            chs = obj.get("choices") or []
            if chs:
                yield chs[0].get("delta") or {}


def _has_image(messages):
    for m in messages:
        if isinstance(m.get("content"), list):
            for p in m["content"]:
                if p.get("type") == "image_url":
                    return True
    return False


def _sum_usage():
    p = sum(int(u.get("prompt_tokens") or 0) for u in USAGE)
    c = sum(int(u.get("completion_tokens") or 0) for u in USAGE)
    return {"prompt": p, "completion": c, "total": p + c, "calls": len(USAGE)}


def _norm(messages):
    """把前端传来的历史整理成接口能吃的格式：允许带图片，超长的截掉。"""
    hist = []
    for m in messages[-12:]:
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        c = m.get("content")
        if isinstance(c, list):
            parts = []
            for p in c:
                if p.get("type") == "text" and p.get("text"):
                    parts.append({"type": "text", "text": str(p["text"])[:4000]})
                elif p.get("type") == "image_url":
                    url = ((p.get("image_url") or {}).get("url") or "")
                    if url.startswith("data:image/") and len(url) < 8_000_000:
                        parts.append({"type": "image_url", "image_url": {"url": url}})
            if parts:
                hist.append({"role": role, "content": parts})
        elif c:
            hist.append({"role": role, "content": str(c)[:4000]})
    return hist


class _Aliases:
    """对外仅传当次对话的学生代号。本地查库、展示时还原，图片需上传前遮盖。"""
    def __init__(self, role, uid):
        students = db.students() if role == "teacher" else [db.student_by_uid(uid)]
        self.by_no, self.by_name, self.show, self.lookup = {}, {}, {}, {}
        for idx, s in enumerate(filter(None, students), 1):
            code = f"学员Z{idx:04d}号"
            no = s.get("username") or s.get("no")
            self.by_no[no] = code
            self.by_name[s["name"]] = code if s["name"] not in self.by_name else "同名学员"
            self.show[code], self.lookup[code] = s["name"], no
        self.codes = re.compile(r"学员Z\d{4,}号")
        names = sorted((n for n in self.by_name if n),key=len,reverse=True)
        self.pattern = re.compile("|".join(map(re.escape,names))) if names else None

    def mask(self, text):
        if self.pattern:
            text = self.pattern.sub(lambda m:self.by_name[m[0]],text)
        return re.sub(r"学号\s*[:：]?\s*([a-zA-Z0-9_-]+)",lambda m:self.by_no.get(m[1],m[0]),text)

    def hide(self, obj):
        if isinstance(obj, list):
            return [self.hide(x) for x in obj]
        if isinstance(obj, dict):
            if obj.get("no") in self.by_no and "name" in obj:
                obj = {**obj, "name":self.by_no[obj["no"]]}
                del obj["no"]
            if obj.get("type")=="image_url":
                return obj
            return {self.by_no.get(k, k):v if k in ("role","type") else self.hide(v) for k,v in obj.items()}
        if isinstance(obj,str):
            return self.mask(obj)
        return obj

    def restore(self, text):
        return self.codes.sub(lambda m:self.show.get(m[0],m[0]),text)

    def tool(self, role, uid, name, fn, args):
        for k in ("name","a","b"):
            if isinstance(args.get(k),str):
                args[k]=self.lookup.get(args[k],args[k])
        return self.hide(_run_tool(role, uid, name, fn, args))

    def stream(self, chunks):
        buf = ""
        for part in chunks:
            if part.get("content"):
                buf += part["content"]
                # 代号可能跨多个流式片段。
                suffix = re.search(r"(?:学|学员|学员Z\d*)$", buf)
                end = suffix.start() if suffix else len(buf)
                part = {**part,"content":self.restore(buf[:end])}
                buf = buf[end:]
            yield part
        if buf:
            yield {"content":buf}


def run(role, uid, name, messages, model_key=DEFAULT_MODEL):
    """messages: [{"role":"user"/"assistant","content":"..."}]，前端自己保存历史。"""
    USAGE.clear()
    tools = TOOLS_TEACHER if role == "teacher" else TOOLS_STUDENT
    sys_prompt = (SYS_TEACHER if role == "teacher" else SYS_STUDENT)
    aliases = _Aliases(role,uid)
    sys_prompt += "\n学生以学员代号标识，查询与回复时请原样保留代号。"
    convo = [{"role": "system", "content": sys_prompt}] + aliases.hide(_norm(messages))

    used = []
    for _ in range(MAX_ROUNDS):
        msg = _chat(convo, tools, model_key)
        calls = msg.get("tool_calls") or []
        if not calls:
            return {"ok": True, "reply": aliases.restore((msg.get("content") or "").strip()),
                    "tools": used, "usage": _sum_usage(),
                    "model": MODELS.get(model_key, MODELS[DEFAULT_MODEL])["label"]}
        convo.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            fn = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except Exception:
                args = {}
            res = aliases.tool(role, uid, name, fn, args)
            used.append(fn)
            convo.append({
                "role": "tool",
                "tool_call_id": c["id"],
                "content": json.dumps(res, ensure_ascii=False) if not isinstance(res, str) else res,
            })
    return {"ok": True, "reply": "查的东西有点多，我先说结论：需要我再细看哪一块，你说一声。",
            "tools": used, "usage": _sum_usage()}


def run_stream(role, uid, name, messages, model_key=DEFAULT_MODEL, task_id=None):
    """流式版：边算边吐，前端能看到"思路"和查询步骤。

    yield 的事件：
      {"type":"delta","text":...}   正文/思路增量（前端自己按 [[思路]] 标记分块）
      {"type":"tool","name":...}    开始查某个数据
      {"type":"error","text":...}
      {"type":"done","tools":[...],"model":"..."}
    """
    USAGE.clear()
    key = model_key if model_key in MODELS else DEFAULT_MODEL
    m = MODELS[key]
    if not m["vision"] and _has_image(messages):
        yield {"type": "error", "text": "请切换到「能看图」分组后再发送图片。"}
        yield {"type": "done", "tools": [], "model": m["label"]}
        return

    tools = TOOLS_TEACHER if role == "teacher" else TOOLS_STUDENT
    sys_prompt = (SYS_TEACHER if role == "teacher" else SYS_STUDENT)
    if role=="teacher" and type(task_id) is int and task_id>0:
        sys_prompt += f"\n老师正在看作业 {task_id}，未指定其他作业时调用工具请传 task_id={task_id}。"
    aliases = _Aliases(role,uid)
    sys_prompt += "\n学生以学员代号标识，查询与回复时请原样保留代号。"
    convo = [{"role": "system", "content": sys_prompt}] + aliases.hide(_norm(messages))

    used = []
    for _ in range(MAX_ROUNDS):
        calls = {}
        for delta in aliases.stream(_stream_chat(convo, tools, key)):
            if delta.get("content"):
                yield {"type": "delta", "text": delta["content"]}
            for tc in delta.get("tool_calls") or []:
                i = tc.get("index", 0)
                slot = calls.setdefault(i, {"id": "", "type": "function",
                                            "function": {"name": "", "arguments": ""}})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                f = tc.get("function") or {}
                if f.get("name"):
                    slot["function"]["name"] += f["name"]
                if f.get("arguments"):
                    slot["function"]["arguments"] += f["arguments"]
        if not calls:
            break

        tool_calls = [calls[k] for k in sorted(calls)]
        convo.append({"role": "assistant", "content": "", "tool_calls": tool_calls})
        for c in tool_calls:
            fn = c["function"]["name"] or "?"
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except Exception:
                args = {}
            res = aliases.tool(role, uid, name, fn, args)
            used.append(fn)
            yield {"type": "tool", "name": fn}
            convo.append({
                "role": "tool",
                "tool_call_id": c["id"],
                "content": json.dumps(res, ensure_ascii=False) if not isinstance(res, str) else res,
            })

    yield {"type": "done", "tools": used, "model": m["label"], "usage": _sum_usage()}
