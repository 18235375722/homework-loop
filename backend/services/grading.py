"""自动批改 + 可信度判定。

流程：
    1. 同一份作业调用 g1 = grade_once(sub, attempt=1)
    2. 再调用一次 g2 = grade_once(sub, attempt=2)
    3. compare_grades(g1, g2) 逐题比对「对/错」，得出矛盾题号
    4. decide_status(质量分, 矛盾题) 给出 routed 状态

grade_once 是对外部批改服务的统一封装，mock 与真实服务返回结构完全一致：
    {
      "provider": "mock",
      "model": "mock-grader-A",
      "items": [
        {"qno": 1, "point": "概念辨析", "student_answer": "x=2",
         "correct": True, "item_conf": 0.93, "error_type": ""},
        ...
      ]
    }
"""

import hashlib

from .. import config

# --------------------------------------------------------------------------
# 题库：题目 → 知识点 → 典型错误类型
# 真实场景里这份映射应该来自教师上传的答案 + 知识点标注
# --------------------------------------------------------------------------
QUESTION_BANK = [
    {"qno": 1, "point": "方程概念辨析", "error_type": "概念混淆", "correct": "x=3", "wrong": ["x=-3", "无解"]},
    {"qno": 2, "point": "配方法步骤", "error_type": "步骤缺失", "correct": "(x-2)²=5", "wrong": ["x²-4x=1", "(x-4)²=5"]},
    {"qno": 3, "point": "符号运算", "error_type": "计算失误", "correct": "x₁=5, x₂=-1", "wrong": ["x₁=5, x₂=1", "x₁=-5, x₂=-1"]},
    {"qno": 4, "point": "应用题建模", "error_type": "审题偏差", "correct": "20%", "wrong": ["25%", "18%"]},
    {"qno": 5, "point": "分式化简", "error_type": "计算失误", "correct": "1/(x+2)", "wrong": ["1/(x-2)", "x+2"]},
    {"qno": 6, "point": "函数图像平移", "error_type": "概念混淆", "correct": "向右平移2个单位", "wrong": ["向左平移2个单位", "向上平移2个单位"]},
    {"qno": 7, "point": "含参分类讨论", "error_type": "步骤缺失", "correct": "k>0 或 k=-1", "wrong": ["k>0", "k≥0"]},
    {"qno": 8, "point": "实际情境取值", "error_type": "审题偏差", "correct": "6 米", "wrong": ["5 米", "8 米"]},
]


def _ratio(*parts) -> float:
    """稳定伪随机 [0,1)，保证同一份作业两次运行结果一致。"""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return int(hashlib.md5(raw).hexdigest()[:8], 16) / 0xFFFFFFFF


# --------------------------------------------------------------------------
# 统一批改入口
# --------------------------------------------------------------------------
def grade_once(submission: dict, attempt: int) -> dict:
    """对一份作业执行一次批改。

    submission: {id, student_no, text_answer, image_path, ...}
    attempt   : 1 或 2，用于区分两轮（同一接口两次调用 / 两个模型）
    """
    provider = config.GRADER_PROVIDER
    if provider == "tencent":
        return _grade_by_tencent(submission, attempt)
    if provider == "volc":
        return _grade_by_volc(submission, attempt)
    return _grade_mock(submission, attempt)


def grade_twice(submission: dict) -> tuple[dict, dict]:
    """两次批改。两次都走同一个统一入口，便于日后换成两个模型只改这里。"""
    g1 = grade_once(submission, attempt=1)
    g2 = grade_once(submission, attempt=2)
    return g1, g2


# --------------------------------------------------------------------------
# mock 实现
# --------------------------------------------------------------------------
def _grade_mock(submission: dict, attempt: int) -> dict:
    """模拟批改。

    第 1 轮：模型 A（OCR + 大模型判题）
    第 2 轮：模型 B（换提示词重判，模拟真实环境中的第二次独立判定）
    少量题目会在两轮之间翻转，用来触发「低可信度退回」分支。
    """
    key = f"{submission.get('student_no','')}-{submission.get('id','')}"
    items = []

    for q in QUESTION_BANK:
        base = _ratio(key, q["qno"], "skill")
        correct = base > 0.38          # 约 62% 学生做对该题

        # 第二轮独立判定：约 4.5% 的题会给出不同结论（单份作业约 70% 直接通过）
        flip = _ratio(key, q["qno"], "flip", attempt) < 0.045
        verdict = (not correct) if (attempt == 2 and flip) else correct

        # 识别置信度：判错 + 翻转的题，置信度通常更低
        conf_base = _ratio(key, q["qno"], "conf", attempt)
        item_conf = round(0.62 + conf_base * 0.36, 2)
        if attempt == 2 and flip:
            item_conf = round(min(item_conf, 0.68), 2)

        student_answer = q["correct"] if correct else q["wrong"][int(base * 10) % len(q["wrong"])]
        items.append(
            {
                "qno": q["qno"],
                "point": q["point"],
                "student_answer": student_answer,
                "correct_answer": q["correct"],
                "correct": verdict,
                "item_conf": item_conf,
                "error_type": "" if verdict else q["error_type"],
            }
        )

    return {
        "provider": "mock",
        "model": "mock-grader-A" if attempt == 1 else "mock-grader-B(recheck)",
        "items": items,
    }


# --------------------------------------------------------------------------
# 真实批改服务（占位）
# --------------------------------------------------------------------------
def _grade_by_tencent(submission: dict, attempt: int) -> dict:
    """TODO(接入腾讯云试题批改 Agent)：
    1. 读取 config.TENCENT_SECRET_ID / SECRET_KEY
    2. 把 image_path 指向的图片上传到 COS 或直接传 base64
    3. 调用试题批改接口，拿到逐题结果（题号、学生答案、是否正确、置信度）
    4. 映射成 {"provider","model","items":[...]}，字段名保持不变
    注意：第二次调用时换一套 prompt / temperature，保证两次是独立判定。
    """
    raise NotImplementedError(
        "腾讯云批改尚未接入：请实现 _grade_by_tencent，或把 GRADER_PROVIDER 设回 mock"
    )


def _grade_by_volc(submission: dict, attempt: int) -> dict:
    """TODO(接入火山引擎作业批改)：
    同上，返回结构保持 {"provider","model","items":[...]}。
    """
    raise NotImplementedError(
        "火山引擎批改尚未接入：请实现 _grade_by_volc，或把 GRADER_PROVIDER 设回 mock"
    )


# --------------------------------------------------------------------------
# 两次结果比对 + 可信度判定
# --------------------------------------------------------------------------
def compare_grades(g1: dict, g2: dict) -> dict:
    """逐题比对两轮批改的「对/错」是否一致。

    返回：
        {"conflicts": [题号...], "pairs": [{qno, ai1, ai2, agree, point}...],
         "agree_rate": 0.0-1.0, "min_conf": float}
    """
    m2 = {it["qno"]: it for it in g2.get("items", [])}
    conflicts, pairs, confs = [], [], []

    for it in g1.get("items", []):
        other = m2.get(it["qno"])
        if not other:
            continue
        agree = bool(it.get("correct")) == bool(other.get("correct"))
        if not agree:
            conflicts.append(it["qno"])
        pairs.append(
            {
                "qno": it["qno"],
                "point": it.get("point", ""),
                "ai1": bool(it.get("correct")),
                "ai2": bool(other.get("correct")),
                "agree": agree,
            }
        )
        confs.append(min(float(it.get("item_conf", 0)), float(other.get("item_conf", 0))))

    return {
        "conflicts": conflicts,
        "pairs": pairs,
        "agree_rate": round((len(pairs) - len(conflicts)) / len(pairs), 3) if pairs else 0.0,
        "min_conf": min(confs) if confs else 0.0,
    }


def decide_status(quality: dict, compare: dict) -> tuple[str, str]:
    """可信度路由规则（三段式，只有第一段会进入班级统计）。

    返回 (status, reject_reason)
        passed         直接通过
        low_confidence 低可信度退回教师
        unrecognizable 不可识别退回
    """
    if not quality.get("passed"):
        labels = "、".join(i["label"] for i in quality.get("issues", [])) or "照片不可识别"
        return "unrecognizable", f"照片质量分 {quality.get('score')} 低于阈值，主要问题：{labels}"

    if compare["conflicts"]:
        qnos = "、".join(f"第{n}题" for n in compare["conflicts"])
        return "low_confidence", f"{qnos}批改矛盾"

    return "passed", ""
