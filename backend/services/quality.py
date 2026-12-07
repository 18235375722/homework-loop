"""照片质量前置筛选。

对外只暴露 check_photo(file_bytes, filename) -> dict：
    {
      "score": 0-100,
      "passed": bool,
      "issues": [{"tag": "blur", "label": "模糊", "hint": "..."}],
      "provider": "mock",
    }

替换真实服务时，只要保持返回值结构不变，其余业务代码一行都不用改。
"""

import hashlib

from .. import config

# 每个问题标签对应的学生端提示语
ISSUE_LIBRARY = {
    "blur": ("模糊", "照片对焦不清，文字边缘发虚。请把手机放稳、轻点屏幕对焦后重拍。"),
    "dark": ("过暗", "光线太暗，系统看不清笔迹。请到窗边或开台灯后重拍。"),
    "skew": ("倾斜", "拍摄角度太斜，纸面变形明显。请尽量正对纸面、平行拍摄。"),
    "blocked": ("遮挡", "有手指或阴影挡住了作答区域，请移开遮挡物。"),
    "low_res": ("低分辨率", "图片像素太少，放大后看不清。请在相机设置里用原图/高清模式拍摄。"),
}

# mock 模式下可能抛出的问题标签（按权重从高到低）
_ISSUE_WEIGHTS = ["blur", "dark", "skew", "low_res", "blocked"]


def _seed_ratio(*parts) -> float:
    """把输入映射到 [0,1) 的稳定伪随机数，保证同一张图每次得分一致，方便演示和回归测试。"""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.md5(raw).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def check_photo(file_bytes: bytes, filename: str = "") -> dict:
    """质量检查入口。按 config.QUALITY_PROVIDER 分派到不同实现。"""
    provider = config.QUALITY_PROVIDER
    if provider == "apify":
        return _check_by_apify(file_bytes, filename)
    if provider == "opencv":
        return _check_by_opencv(file_bytes, filename)
    return _check_mock(file_bytes, filename)


# --------------------------------------------------------------------------
# 实现一：mock（默认，无需任何外部依赖）
# --------------------------------------------------------------------------
def _check_mock(file_bytes: bytes, filename: str = "") -> dict:
    """模拟质量检测。

    真实实现里应该看：拉普拉斯方差（模糊）、平均亮度（过暗）、
    Hough 直线角度（倾斜）、文字区域占比（遮挡）、短边像素（低分辨率）。
    这里用「文件体积 + 文件名」做稳定哈希，模拟出一个 0-100 的分数，
    让两条分支（通过 / 退回重拍）在演示时都能被触发。
    """
    force = config.DEMO_FORCE_QUALITY
    if force:
        score = max(0, min(100, int(force)))
    else:
        size_kb = max(len(file_bytes), 1) / 1024
        size_bonus = min(25.0, size_kb / 40)          # 体积越大，通常越清晰
        score = 52 + _seed_ratio(filename, len(file_bytes)) * 40 + size_bonus
        score = int(max(10, min(99, score)))

    issues = []
    if score < config.QUALITY_THRESHOLD:
        # 分数越低，问题越多；至少给一条可执行的重拍建议
        count = 1 if score >= config.QUALITY_THRESHOLD - 15 else 2
        base = int(_seed_ratio(filename, "issue") * len(_ISSUE_WEIGHTS))
        for i in range(count):
            tag = _ISSUE_WEIGHTS[(base + i) % len(_ISSUE_WEIGHTS)]
            label, hint = ISSUE_LIBRARY[tag]
            issues.append({"tag": tag, "label": label, "hint": hint})

    return {
        "score": score,
        "passed": score >= config.QUALITY_THRESHOLD,
        "issues": issues,
        "provider": "mock",
        "threshold": config.QUALITY_THRESHOLD,
    }


# --------------------------------------------------------------------------
# 实现二：Apify 图片质量 Actor（占位）
# --------------------------------------------------------------------------
def _check_by_apify(file_bytes: bytes, filename: str = "") -> dict:
    """TODO(接入 Apify)：
    1. pip install apify-client
    2. client = ApifyClient(config.APIFY_TOKEN)
    3. 先把图片上传成可访问 URL（Apify 需要公网 URL），
       或用 run_input={"imageBase64": ...} 如果该 Actor 支持
    4. run = client.actor(config.APIFY_QUALITY_ACTOR).call(run_input={...})
    5. 从 dataset 里取 blurScore / brightness / skewAngle 等字段，
       映射成本函数的 score + issues
    """
    raise NotImplementedError(
        "Apify 质量检查尚未接入：请实现 _check_by_apify，或把 QUALITY_PROVIDER 设回 mock"
    )


# --------------------------------------------------------------------------
# 实现三：自建 OpenCV 检测（占位）
# --------------------------------------------------------------------------
def _check_by_opencv(file_bytes: bytes, filename: str = "") -> dict:
    """TODO(接入 OpenCV)：
    import cv2, numpy as np
    img = cv2.imdecode(np.frombuffer(file_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
    blur  = cv2.Laplacian(img, cv2.CV_64F).var()      # < 100 判模糊
    bright = img.mean()                                # < 60 判过暗
    h, w = img.shape                                   # min(h,w) < 900 判低分辨率
    倾斜角度可用 cv2.HoughLinesP 估计纸面边缘斜率
    然后把各项阈值折算成 0-100 分。
    """
    raise NotImplementedError(
        "OpenCV 质量检查尚未接入：请实现 _check_by_opencv，或把 QUALITY_PROVIDER 设回 mock"
    )
