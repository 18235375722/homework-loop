"""仅对有理数、一元低次多项式和一元一次方程给出确定结论。无动态执行。"""
import re
import unicodedata
from fractions import Fraction


def _trim(poly):
    while len(poly) > 1 and not poly[-1]:
        poly.pop()
    if len(poly) > 9 or any(max(v.numerator.bit_length(), v.denominator.bit_length()) > 512 for v in poly):
        raise ValueError
    return poly


def _add(a, b, sign=1):
    return _trim([(a[i] if i < len(a) else 0) + sign * (b[i] if i < len(b) else 0)
                  for i in range(max(len(a), len(b)))])


def _mul(a, b):
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] += x * y
    return _trim(out)


def _parse(source):
    text = unicodedata.normalize("NFC", source.strip()).translate(str.maketrans(
        "−×÷＝（）＋－＊／", "-*/=()+-*/")).replace("²", "^2").replace("³", "^3")
    if len(text) > 96 or re.search(r"\d\s+\d|\d\s*/\s*\d+\s*[a-zA-Z(]", text):
        raise ValueError
    text = re.sub(r"\s", "", text)
    text = re.sub(r"(?<=\d)(?=[a-zA-Z(])|(?<=\))(?=\()", "*", text)
    tokens = re.findall(r"(?:\d+(?:\.\d+)?|\.\d+)|[a-zA-Z()+*/^=-]", text)
    if "".join(tokens) != text or len(tokens) > 64:
        raise ValueError
    variables = {x for x in tokens if x.isalpha()}
    if len(variables) > 1:
        raise ValueError
    var = next(iter(variables), "")
    tokens.reverse()

    def expr(level=0):
        if not tokens:
            raise ValueError
        t = tokens.pop()
        if t == "(":
            a = expr()
            if tokens.pop() != ")":
                raise ValueError
        elif t in ("+", "-"):
            a = _mul([1 if t == "+" else -1], expr(3))
        elif t == var:
            a = [Fraction(0), Fraction(1)]
        else:
            a = [Fraction(t)]
        while tokens and {"+": 1, "-": 1, "*": 2, "/": 2, "^": 3}.get(tokens[-1], -1) >= level:
            op = tokens.pop()
            if op == "^":
                power = int(tokens.pop())
                if not 1 <= power <= 8 or (tokens and tokens[-1] == "^"):
                    raise ValueError
                base = a
                for _ in range(power-1):
                    a = _mul(a, base)
            elif op in ("+", "-"):
                a = _add(a, expr(2), 1 if op == "+" else -1)
            else:
                b = expr(3)
                if op == "/":
                    if len(b) != 1 or not b[0]:
                        raise ValueError
                    b = [1/b[0]]
                a = _mul(a, b)
        return a

    p = expr()
    if tokens and tokens[-1] == "=":
        tokens.pop()
        p = _add(p, expr(), -1)
        if len(p) != 2:
            raise ValueError
        result = ("solution", var, -p[0]/p[1])
    else:
        result = ("expr", var, p)
    if tokens:
        raise ValueError
    return result


def equivalent(left, right):
    """True/False/None，无法证明时保持未知。"""
    try:
        a, b = _parse(left), _parse(right)
        if a[:2] != b[:2]:
            return None
        return a[2] == b[2]
    except (ArithmeticError, ValueError, IndexError, TypeError, AttributeError):
        return None


def guard(items, subject):
    for item in items:
        answer = item.get("answer", "")
        if item["confidence"] < .3 or any(k in answer for k in ("无法辨认", "看不清", "无法识别")):
            item.update(need_review=1, reason="字迹不清，请核对原卷")
        elif item.get("need_review"):
            item.setdefault("reason", "把握不足六成" if item["confidence"] < .6 else "题号或题量不一致")
        if not any(k in (subject or "") for k in ("数学", "代数", "算术", "微积分")):
            continue
        same = equivalent(answer, item.get("correct_answer", ""))
        if same is None:
            continue
        item["math_check"] = "等价" if same else "不等价"
        if same != bool(item["correct"]):
            item.update(need_review=1, reason="等价校验与判读冲突，请核对")
