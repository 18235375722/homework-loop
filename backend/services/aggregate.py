"""全班共性弱点提炼 + 讲评材料生成。

统计口径非常严格：只统计 status='passed' 且 released=1 的作业。
被教师改过的低可信度作业不进统计，避免把"AI 拿不准"污染教学结论。
"""

from .. import config
from ..db import get_conn, _loads

# 每道题对应的讲评变式题（真实项目里可以让大模型现场生成，这里先给模板）
VARIANT_TEMPLATES = {
    "方程概念辨析": [
        "判断：若 x=2 是方程 x²+mx-6=0 的解，则 m=____，并说明理由。",
        "下列各式中，哪些是一元二次方程？①x²+1=0 ②2x+1=0 ③x²+2xy=0 ④1/x²=1",
    ],
    "配方法步骤": [
        "用配方法解 x²-6x+5=0，写出配方后的等价形式。",
        "把 2x²-8x+3 化成 a(x-h)²+k 的形式，并写出 h、k。",
    ],
    "符号运算": [
        "解方程 3(x-2)²=12，注意两根的符号。",
        "解方程 x²-4x-5=0，并检验两根之和与两根之积。",
    ],
    "应用题建模": [
        "某商品原价 200 元，连续两次降价相同百分率后为 128 元，求每次降价的百分率。",
        "长方形周长 36m、面积 80m²，求长和宽，并说明取值取舍的依据。",
    ],
    "分式化简": [
        "化简 (x²-4)/(x²+4x+4)，并写出取值限制。",
        "化简 1/(x-1) - 1/(x+1)，并说明通分时易错的一步。",
    ],
    "函数图像平移": [
        "把 y=x² 的图像先向右平移 3 个单位、再向下平移 1 个单位，写出解析式。",
        "y=2(x+1)²-3 由 y=2x² 经过怎样的平移得到？",
    ],
    "含参分类讨论": [
        "关于 x 的方程 kx²-2x+1=0 有实数根，求 k 的取值范围（注意 k=0）。",
        "若方程 x²-2x+m=0 有两个不相等实根，求 m 的范围并画数轴表示。",
    ],
    "实际情境取值": [
        "用 20m 篱笆围矩形菜地，面积为 24m²，求边长并说明哪组解符合实际。",
        "小球高度 h=20t-5t²，求小球落地时间，并解释负根为何舍去。",
    ],
}

TEACHING_TIPS = {
    "方程概念辨析": "讲评时先让学生用自己的话说清“什么是一元二次方程”，再用反例（含分式、含两个未知数）做对比辨析。",
    "配方法步骤": "把配方拆成“移项—系数化 1—加一次项系数一半的平方”三步，让学生逐步对拍，避免跳步。",
    "符号运算": "把符号错误单独拎出来做“只改符号”的专项小练，强调两根之积的符号检验。",
    "应用题建模": "先圈关键词再设未知数：增长率用 a(1±x)ⁿ，面积题先写等量关系再解方程。",
    "分式化简": "化简前先写“定义域”，化简后回头核对定义域，形成固定动作。",
    "函数图像平移": "统一口诀“左加右减、上加下减”，并用顶点坐标验证，而不是死记结论。",
    "含参分类讨论": "含参方程第一句先问“二次项系数是否为 0”，把分类讨论的意识变成条件反射。",
    "实际情境取值": "解出方程后强制加一步“回到情境检验”，把不符合实际的根写清舍弃理由。",
}


def build_insights(task_id: int) -> dict:
    """按题号聚合错误率，取前 5 道共性错题，并生成变式题与教学提示。"""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, student_name, student_no, final_items, grade1
               FROM submissions
               WHERE task_id = ? AND status = 'passed' AND released = 1""",
            (task_id,),
        ).fetchall()

    if not rows:
        return {
            "sample_size": 0,
            "questions": [],
            "note": "暂无已释放的直接通过作业，无法生成班级共性弱点。",
        }

    # qno -> {point, total, wrong, students, error_types}
    bucket: dict[int, dict] = {}
    for row in rows:
        items = _loads(row["final_items"], []) or _loads(row["grade1"], {}).get("items", [])
        for it in items:
            qno = it.get("qno")
            if qno is None:
                continue
            slot = bucket.setdefault(
                qno,
                {"qno": qno, "point": it.get("point", ""), "total": 0, "wrong": 0,
                 "students": [], "error_types": {}},
            )
            slot["total"] += 1
            if not it.get("correct"):
                slot["wrong"] += 1
                slot["students"].append(row["student_name"])
                et = it.get("error_type") or "概念混淆"
                slot["error_types"][et] = slot["error_types"].get(et, 0) + 1

    questions = []
    for slot in bucket.values():
        if slot["wrong"] == 0 or slot["total"] == 0:
            continue
        rate = slot["wrong"] / slot["total"]
        main_error = max(slot["error_types"].items(), key=lambda kv: kv[1])[0] if slot["error_types"] else ""
        point = slot["point"]
        questions.append(
            {
                "qno": slot["qno"],
                "point": point,
                "error_rate": round(rate * 100, 1),
                "wrong_count": slot["wrong"],
                "involved": slot["wrong"],
                "total": slot["total"],
                "students": slot["students"][:8],
                "main_error_type": main_error,
                "error_type_dist": slot["error_types"],
                "variants": VARIANT_TEMPLATES.get(point, [])[:2],
                "teaching_tip": TEACHING_TIPS.get(point, "针对该知识点做一次集中讲评，并配 1-2 道同类变式题当堂检测。"),
            }
        )

    questions.sort(key=lambda q: (q["error_rate"], q["wrong_count"]), reverse=True)
    top5 = questions[:5]

    return {
        "sample_size": len(rows),
        "threshold": config.QUALITY_THRESHOLD,
        "questions": top5,
        "note": "" if top5 else "本次作业整体掌握良好，暂无明显共性错题。",
    }
