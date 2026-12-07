"""全局配置。

所有可切换的外部服务（照片质量检查、作业批改）都通过环境变量选择实现，
默认全部走 mock，保证不联网也能把整条链路跑通。
"""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "app.db"))

# ---------------- 业务阈值 ----------------

# 照片质量分低于该值 -> 不可识别退回（学生端当场要求重拍）
QUALITY_THRESHOLD = int(os.environ.get("QUALITY_THRESHOLD", "60"))

# 两次批改中，单题识别置信度低于该值也视为"拿不准"
ITEM_CONF_THRESHOLD = float(os.environ.get("ITEM_CONF_THRESHOLD", "0.75"))

# ---------------- 照片质量检查 ----------------
# mock   : 本地模拟（默认，无依赖）
# apify  : Apify 上的图片质量 Actor
# opencv : 自建 OpenCV 检测（需自行装 opencv-python）
QUALITY_PROVIDER = os.environ.get("QUALITY_PROVIDER", "mock")
APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
APIFY_QUALITY_ACTOR = os.environ.get(
    "APIFY_QUALITY_ACTOR", "your-actor~image-quality-checker"
)

# ---------------- 作业批改 ----------------
# mock    : 本地模拟（默认）
# tencent : 腾讯云试题批改 Agent
# volc    : 火山引擎作业批改
GRADER_PROVIDER = os.environ.get("GRADER_PROVIDER", "mock")

TENCENT_SECRET_ID = os.environ.get("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.environ.get("TENCENT_SECRET_KEY", "")

VOLC_ACCESS_KEY = os.environ.get("VOLC_ACCESS_KEY", "")
VOLC_SECRET_KEY = os.environ.get("VOLC_SECRET_KEY", "")

# 两次批改策略：same_endpoint（同一接口调两次） / two_models（两个模型/提示词）
GRADE_PASS_STRATEGY = os.environ.get("GRADE_PASS_STRATEGY", "two_models")

# ---------------- 演示辅助 ----------------
# 设为 0-100 的整数可强制所有上传照片得到固定质量分，方便演示某一条分支
DEMO_FORCE_QUALITY = os.environ.get("DEMO_FORCE_QUALITY", "")
