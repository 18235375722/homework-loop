"""配置读取：优先环境变量，其次 server/config.json。

环境变量：
    GRADE_API_KEY     模型服务密钥（必填）
    GRADE_BASE_URL    接口地址，默认火山方舟
    GRADE_MODEL       模型 / 推理接入点 ID（必填）
    GRADE_TIMEOUT     单次请求超时秒数，默认 60

config.json 示例见 config.example.json。
"""
import json
import os
from pathlib import Path

_DIR = Path(__file__).resolve().parent


def _file_cfg() -> dict:
    p = _DIR / "config.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


_FILE = _file_cfg()


def get(key: str, default: str = "") -> str:
    """环境变量 GRADE_<KEY> 优先，其次 config.json 的 key，最后默认值。"""
    return os.environ.get("GRADE_" + key.upper()) or _FILE.get(key) or default


API_KEY = get("api_key")
BASE_URL = get("base_url", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
MODEL = get("model")
TIMEOUT = int(get("timeout", "60") or 60)

# 是否让模型先“深度思考”再作答。
# 关掉（默认）一份作业约 5~10 秒；打开后同一份要 90 秒左右，因为模型会先写几千 token 的内部推理。
# 选择题、填空、口算这类关掉足够；大题要写完整步骤时再打开更稳。
THINKING = str(get("thinking", "false")).lower() in ("1", "true", "yes", "on")

# 批改用的模型池：第一个是主力，额度用完/模型不可用就自动换下一个。
# config.json 里写 "models": ["...", "..."]；不写就退回单个 model。
_raw_pool = _FILE.get("models") or []
if isinstance(_raw_pool, str):
    _raw_pool = [x.strip() for x in _raw_pool.split(",") if x.strip()]
MODEL_POOL = [x for x in _raw_pool if x] or ([MODEL] if MODEL else [])

# 未配置密钥或模型时，服务仍可启动，只是前端会回退到本地判题
READY = bool(API_KEY and MODEL)
