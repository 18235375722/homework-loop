"""批改服务：不再依赖固定题库。

模型会自己读题、自己解题、再判断学生对错——
老师上传了参考答案时以答案为准，没上传就让模型独立作答。
"""
import base64
import json
import re
import socket
import urllib.error
import urllib.request

from . import config


class GraderError(Exception):
    pass


class GraderTimeout(GraderError):
    """等模型超时。单独分一类：这种情况不该重试，越重试等得越久。"""


class _ModelDown(Exception):
    """这个模型用不了（额度用完/没开通/限流/服务异常），换下一个。"""
    def __init__(self, model, why):
        self.model, self.why = model, why
        super().__init__(f"{model}: {why}")


_cur = {"i": 0}          # 记住上次成功的模型，下次还先用它
_CHOICE_FILE = config._DIR / "data" / "model_choice.json"


def load_choice():
    """启动时读老师上次选的批改模型，把它挪到池子第一位。"""
    try:
        m = json.loads(_CHOICE_FILE.read_text(encoding="utf-8")).get("model")
    except Exception:
        return False
    return set_primary(m, save=False)


def set_primary(model, save=True):
    """把某个模型设成批改主力（挪到池子最前面）。"""
    pool = config.MODEL_POOL
    if model not in pool:
        return False
    pool.insert(0, pool.pop(pool.index(model)))
    _cur["i"] = 0
    if save:
        try:
            _CHOICE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _CHOICE_FILE.write_text(json.dumps({"model": model}, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return True


def current_model():
    pool = config.MODEL_POOL
    return pool[_cur["i"] % len(pool)] if pool else config.MODEL


def _payload(model, messages, max_tokens):
    """不同家模型吃不同参数：kimi 只认 temperature=0.6；思考一律关掉，
    否则 deepseek/glm/kimi 会先写几千 token 推理，正文里连 JSON 都出不来。"""
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens,
               "temperature": 0.6 if model.startswith("kimi") else 0.1}
    if not config.THINKING:
        payload["thinking"] = {"type": "disabled"}
    return payload


def _send(payload):
    req = urllib.request.Request(
        config.BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + config.API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=config.TIMEOUT) as r:
        return json.loads(r.read().decode())


def _once(model, messages, max_tokens):
    payload = _payload(model, messages, max_tokens)
    for attempt in (0, 1):
        try:
            data = _send(payload)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:300]
            # 个别模型不认 thinking 参数：去掉再试一次，不算模型不可用
            if attempt == 0 and e.code == 400 and "thinking" in detail.lower():
                payload.pop("thinking", None)
                continue
            code = ""
            try:
                code = json.loads(detail)["error"]["code"]
            except Exception:
                pass
            # 密钥本身有问题时换模型也没用，直接抛
            if e.code in (401, 403) and "Quota" not in code and "Balance" not in code:
                raise GraderError(f"模型接口返回 {e.code}：{detail}")
            raise _ModelDown(model, f"HTTP {e.code} {code or detail[:80]}")
        except Exception as e:
            if isinstance(e, socket.timeout) or "timed out" in str(e).lower():
                raise _ModelDown(model, "超时")
            raise _ModelDown(model, str(e)[:80])
    else:
        raise _ModelDown(model, "参数不被接受")
    try:
        return data["choices"][0]["message"]["content"]
    except Exception:
        raise _ModelDown(model, "返回结构异常")


def _post(messages, max_tokens=1500):
    """按模型池顺序试：主力不可用就自动换下一个，成功了就固定用它。"""
    if not config.READY:
        raise GraderError("服务端未配置密钥")
    pool = config.MODEL_POOL or [config.MODEL]
    n = len(pool)
    start = _cur["i"] % n
    last = None
    for k in range(n):
        idx = (start + k) % n
        model = pool[idx]
        try:
            out = _once(model, messages, max_tokens)
            if idx != start:
                print(f"[批改] 改用 {model}", flush=True)
            _cur["i"] = idx
            return out
        except _ModelDown as e:
            last = e
            print(f"[批改] {e.why}，跳过 {model}", flush=True)
            _cur["i"] = (idx + 1) % n
            continue
    raise GraderError(f"所有模型都不可用（最后：{last.why if last else '未知'}）")


SYSTEM = (
    "你是一位经验丰富的中学老师，正在批改学生交上来的作业。"
    "你能读懂手写内容，也会自己解题判断对错。"
    "只输出 JSON，不要解释、不要代码块。"
)

GRADE_PROMPT = r"""请批改这份作业照片。

铁律（很重要）：
- 只判照片里真实印出来的题目。照片里没有的题绝对不要补、不要猜、不要按常见题型往下续写。
- 只看到几道就只写几道；看不清题号的，按从上到下顺序编号。
- 看不清学生写了什么，answer 写「无法辨认」，confidence 给 0.3 以下。

要求：
1. 找出照片里学生作答的每一道题（按题号或从上到下顺序），识别学生写下的最终答案。
2. 你自己独立解一遍这道题，写出正确答案。
3. 判断对错：结论正确即算对，过程有小瑕疵不扣分，空着没写算错。
4. 每题给一个考点（知识点），4~8 个字（例如「配方法」「函数图像平移」「增长率建模」）。
5. 判错时给错因类型，只能从这四个里选：概念混淆 / 计算失误 / 审题偏差 / 步骤缺失；没作答写「未作答」。
6. confidence 取 0~1：字迹模糊、被遮挡、无法确定学生写的是什么时给 0.5 以下。
7. 最多 20 题，不要把不同题号合并成一题。
8. 每题给一段解析 analysis（40~80 字），要点必须用 "1. 2. 3." 编号分行写：
   1 先写这题考什么；2 再写正确解法怎么走；3 判错的写学生错在哪一步。只有一条要点时不用编号。
9. summary 写 80~140 字，按 "1. 2. 3." 编号分行：1 整体掌握情况（哪几类稳、哪几类不稳）；2 主要问题；3 具体建议（下一步练什么）。

分行用 \n 表示，编号统一用阿拉伯数字加点和空格。解析和评语里不要加粗、不要用符号列表（- * 之类）。

{answer_hint}

只输出 JSON（说明：\n 是换行，照这个格式写编号）：
{{"items":[{{"no":"1","point":"配方法","answer":"学生写的答案","correct_answer":"正确答案","correct":true,"error_type":"","confidence":0.95,"analysis":"1. 考查配方法解一元二次方程\n2. 先把二次项系数化为1，再两边加一次项系数一半的平方\n3. 学生直接开方，漏掉了常数项"}}],"summary":"1. 基础题稳，配方法和图像题不稳\n2. 主要问题是配方步骤漏项\n3. 建议再练5道二次项系数不为1的配方题"}}"""

HANDOUT_PROMPT = """这是一次课堂作业中全班错误率最高的几道题。请为每一道生成讲评材料。

题目信息：
{info}

要求：
1. 每道题出 1~2 道讲评变式题：与原题同考点、换情境或换数字，题干完整、可直接印给学生做，不要给答案。
2. 每道题配一句教学提示：指出学生为什么会错、课堂该怎么讲，40 字以内。
3. 只输出 JSON：{{"items":[{{"point":"考点","variants":["变式题1","变式题2"],"tip":"教学提示"}}]}}"""



def _json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    s, e = text.find("{"), text.rfind("}")
    if s < 0 or e <= s:
        raise GraderError("模型没有返回 JSON")
    try:
        return json.loads(text[s : e + 1])
    except Exception as ex:
        raise GraderError(f"JSON 解析失败：{ex}")


def _img_part(raw: bytes, media_type: str):
    b64 = base64.b64encode(raw).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{media_type or 'image/jpeg'};base64,{b64}"}}


# 校验模型的优先级：读图越准的排越前。
# 不能让 lite 当裁判——它会编题、读错答案，会把主力的正确结论也拖成「待确认」。
QUALITY_ORDER = [
    "doubao-seed-2-1-pro-260915",
    "doubao-seed-2-1-pro-260628",
    "doubao-seed-2-1-turbo-260628",
    "kimi-k3-1-pro-261024",
    "glm-5-4-261123",
    "doubao-seed-2-1-lite-260915",
    "deepseek-v4-1-flash-261017",
]


def _verify_model(primary, pool):
    """挑一个比主力不差、又不是它自己的模型当校验。"""
    for m in QUALITY_ORDER:
        if m in pool and m != primary:
            return m
    return next((m for m in pool if m != primary), "")


def _build_messages(photo, media_type, text, answer_text="", answer_photo=None):
    hint = ""
    if (answer_text or "").strip():
        hint = "老师提供的参考答案如下，判分以它为准：\n" + answer_text.strip()[:3000]
    elif answer_photo:
        hint = "第二张图是老师给的参考答案，判分以它为准。"

    content = [{"type": "text", "text": GRADE_PROMPT.format(answer_hint=hint)}]
    if photo:
        content.append(_img_part(photo, media_type))
    if answer_photo:
        content.append(_img_part(answer_photo, "image/jpeg"))
    if (text or "").strip():
        content.append({"type": "text", "text": "学生的文字作答：" + text.strip()[:3000]})

    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": content}]


def _parse_grade(raw_text):
    """把模型输出规整成固定结构；结构不对就抛错，交给上层重试。"""
    data = _json(raw_text)
    items = data.get("items") or []
    if not items:
        raise GraderError("没有识别到题目")
    out, seen = [], {}
    for i, it in enumerate(items[:40], 1):
        no = str(it.get("no") or i).strip()[:8] or str(i)
        seen[no] = seen.get(no, 0) + 1
        if seen[no] > 1:                      # 重号：加上后缀，别让前端对不上
            no = f"{no}-{seen[no]}"
        try:
            conf = float(it.get("confidence"))
        except Exception:
            conf = 0.6                        # 模型偷懒没给：按刚过阈值处理
        out.append({
            "no": no,
            "point": str(it.get("point") or "综合")[:20],
            "answer": str(it.get("answer") or "未作答")[:60],
            "correct_answer": str(it.get("correct_answer") or "")[:80],
            "correct": bool(it.get("correct")),
            "error_type": ("" if it.get("correct") else str(it.get("error_type") or "未作答"))[:10],
            "confidence": max(0.0, min(1.0, conf)),
            "analysis": str(it.get("analysis") or "")[:160],
            "need_review": 0,
            "disagree": 0,
        })
    return {"items": out, "summary": str(data.get("summary") or "")[:300]}


def _judge(model, messages):
    """指定模型判一次；结构不合格重试一次（同模型）。"""
    err = None
    for _ in range(2):
        try:
            return _parse_grade(_once(model, messages, 2600))
        except GraderTimeout:
            raise                      # 超时不重试：再等只会更久
        except (_ModelDown, GraderError) as e:
            err = e
    raise err


def _pool_grade(messages):
    """没有第二个模型时：按池子顺序降级，等价于原来的单模型逻辑。"""
    last = None
    for _ in range(2):
        try:
            return _parse_grade(_post(messages, 2600))
        except GraderTimeout:
            raise
        except (GraderError, _ModelDown) as e:
            last = e
    raise last if isinstance(last, GraderError) else GraderError(str(last))


REVIEW_CONF = 0.60   # 定稿置信度低于这个值 → 退回老师核对


def _merge(ra, rb):
    """两份逐题结果对齐，按「一致就定稿、不一致取更自信那份」合成一份最终结论。

    · 结论一致        → 直接出答案，置信度取两者较低的那个（保守）
    · 结论不一致      → 取置信度更高的那一方的结论出答案，置信度打九折
    · 最终置信度 <0.6 → 退回老师核对（need_review=1）
    · 题数对不上      → 至少一方读错了卷面，整卷退回

    返回不一致的题数，用于日志。
    """
    bmap = {}
    for it in rb["items"]:
        bmap.setdefault(str(it["no"]).strip(), it)

    if len(ra["items"]) != len(rb["items"]):
        # 题数都不一样 = 至少一方读错了卷面，整卷都要人看一眼
        for it in ra["items"]:
            it["need_review"] = 1
            it["disagree"] = 1
        return len(ra["items"])

    disagree = 0
    for it in ra["items"]:
        it["disagree"] = 0
        o = bmap.get(str(it["no"]).strip())
        if o is None:
            it["need_review"] = 1
            it["disagree"] = 1
            disagree += 1
            continue

        ca, cb = float(it["confidence"]), float(o["confidence"])
        if bool(o["correct"]) == bool(it["correct"]):
            # 一致：两个都看对了才敢定稿，取低的那份置信度
            it["need_review"] = 1 if min(ca, cb) < REVIEW_CONF else 0
            it["confidence"] = min(ca, cb)
        else:
            # 不一致：谁更自信听谁的，置信度乘以 0.9 表示仍有分歧
            disagree += 1
            it["disagree"] = 1
            win = it if ca >= cb else o
            it["correct"] = bool(win["correct"])
            it["correct_answer"] = win.get("correct_answer") or it["correct_answer"]
            it["error_type"] = "" if it["correct"] else (win.get("error_type") or "未作答")
            if win.get("analysis"):
                it["analysis"] = win["analysis"]
            it["confidence"] = round(max(ca, cb) * 0.9, 2)
            it["need_review"] = 1 if it["confidence"] < REVIEW_CONF else 0
    return disagree


def grade(photo: bytes | None, media_type: str, text: str | None,
          answer_text: str = "", answer_photo: bytes | None = None) -> dict:
    """单模型判题（保留兼容）。返回 {"items":[...], "summary":str}"""
    messages = _build_messages(photo, media_type, text, answer_text, answer_photo)
    return _pool_grade(messages)


def grade_checked(photo: bytes | None, media_type: str, text: str | None,
                  answer_text: str = "", answer_photo: bytes | None = None) -> dict:
    """双模型交叉判题（参赛版主入口）。

    两个模型并行读同一张卷：
      · 逐题结论一致 → 直接定稿，置信度取较低的那个（保守）
      · 结论不一致   → 取置信度更高那一方的结论出答案，置信度打九折
      · 定稿置信度 <0.6 → 该题标 need_review，退回老师核对

    返回 {"items", "summary", "dual", "disagree", "review", "model", "seconds"}
    """
    if not config.READY:
        raise GraderError("服务端未配置密钥")
    import time as _t
    from concurrent.futures import ThreadPoolExecutor

    t0 = _t.time()
    messages = _build_messages(photo, media_type, text, answer_text, answer_photo)
    pool = list(config.MODEL_POOL or [config.MODEL])
    a = current_model()
    b = _verify_model(a, pool)

    if not b:
        r = _pool_grade(messages)
        r.update(dual=False, disagree=0, model=a, seconds=round(_t.time() - t0, 1))
        return r

    ra = rb = None
    ea = eb = None
    with ThreadPoolExecutor(max_workers=2) as ex:
        fa = ex.submit(_judge, a, messages)
        fb = ex.submit(_judge, b, messages)
        try:
            ra = fa.result()
        except Exception as e:
            ea = e
        try:
            rb = fb.result()
        except Exception as e:
            eb = e

    if ra is None and rb is None:
        # 两个都不行：退回池子再试一圈（池里可能还有第三个模型）
        r = _pool_grade(messages)
        r.update(dual=False, disagree=0, model=a, seconds=round(_t.time() - t0, 1))
        return r

    if ra is None:                     # 主模型挂了，副模型顶上
        print(f"[批改] 主力 {a} 失败（{ea}），改用 {b} 单模型判定", flush=True)
        ra, rb = rb, None
        model_used = b
    else:
        model_used = a

    if rb is None:
        disagree = 0
        for it in ra["items"]:
            it.setdefault("need_review", 0)
            it.setdefault("disagree", 0)
        print(f"[批改] 副模型 {b} 失败（{eb}），本次单模型判定", flush=True)
    else:
        disagree = _merge(ra, rb)

    review = sum(1 for it in ra["items"] if it.get("need_review"))
    ra.update(dual=rb is not None, disagree=disagree, review=review, model=model_used,
              seconds=round(_t.time() - t0, 1))
    print(f"[批改] {model_used} + {b if rb is not None else '-'} "
          f"{ra['seconds']}s，{len(ra['items'])} 题，不一致 {disagree} 题，退回 {review} 题", flush=True)
    return ra


SIMILAR_PROMPT = """学生在下面这道题上答错了。请围绕同一个考点，出 3 道举一反三的练习题，帮他真正掌握。

原题信息：
考点：{point}
学生作答：{answer}
正确答案：{correct_answer}
错因：{error_type}
{analysis}

要求：
1. 三道题难度递进：第 1 题同结构换数字，第 2 题换情境或换问法，第 3 题稍作综合。
2. 题干完整、能直接做，不要出现"同上题""类似地"这种依赖原题的表述。
3. 每题给出简短答案与一句解题要点（25 字以内）。
4. 只输出 JSON：{{"items":[{{"q":"题干","a":"答案","tip":"要点"}}]}}"""


def make_similar(item: dict) -> list[dict]:
    """按一道错题出 3 道同考点的变式题。失败时抛 GraderError。"""
    ana = item.get("analysis") or ""
    if ana:
        ana = "解析：" + ana.replace("\n", " ")[:200]
    data = _json(_post(
        [{"role": "system", "content": "你是学科老师，出题精准、答案可核。只输出 JSON。"},
         {"role": "user", "content": SIMILAR_PROMPT.format(
             point=item.get("point") or "综合",
             answer=item.get("answer") or "（空）",
             correct_answer=item.get("correct_answer") or "（未提供）",
             error_type=item.get("error_type") or "未作答",
             analysis=ana,
         )}],
        1200,
    ))
    out = []
    for g in (data.get("items") or [])[:3]:
        q = str(g.get("q") or "").strip()
        if not q:
            continue
        out.append({"q": q, "a": str(g.get("a") or "").strip(),
                    "tip": str(g.get("tip") or "").strip()})
    if not out:
        raise GraderError("没能出题，稍后再试")
    return out


def make_handout(rows: list[dict]) -> list[dict]:
    """rows: [{point, rate, wrong, total, error_type}] → 变式题 + 教学提示"""
    if not rows:
        return []
    info = "\n".join(
        f"{i+1}. 考点：{r['point']}｜错误率 {r['rate']}%（{r['wrong']}/{r['total']} 人）｜主要错因：{r['error_type']}"
        for i, r in enumerate(rows)
    )
    try:
        data = _json(_post(
            [{"role": "system", "content": "你是备课组长。只输出 JSON。"},
             {"role": "user", "content": HANDOUT_PROMPT.format(info=info)}],
            1600,
        ))
        got = data.get("items") or []
    except GraderError:
        got = []

    out = []
    for i, r in enumerate(rows):
        hit = next((g for g in got if str(g.get("point")) == r["point"]), None)
        if hit is None and i < len(got):
            hit = got[i]
        out.append({
            **r,
            "variants": [str(v)[:120] for v in (hit or {}).get("variants", [])][:2]
            or [f"围绕「{r['point']}」再练一题：改变题目中的数据，重做一遍并说出每一步依据。"],
            "tip": str((hit or {}).get("tip") or "先让学生复述解题思路，再针对错因做一次同类变式。")[:80],
        })
    return out
