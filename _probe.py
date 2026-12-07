import json, sys, urllib.error, urllib.request
sys.path.insert(0, ".")
from server import config

CAND = [
    "doubao-seed-2-1-pro-260915", "doubao-seed-2-1-pro-260628", "doubao-seed-2-1-turbo-260628",
    "doubao-seed-2-1-lite-260915", "doubao-seed-evolving", "doubao-seed-2-0-pro-260215",
    "doubao-seed-2-0-lite-260428", "doubao-seed-2-0-mini-260428",
    "deepseek-v4-1-flash-261017", "deepseek-v4-1-flash-260910", "deepseek-v4-1-flash-economy-261017",
    "deepseek-v4-pro-ga-260813", "glm-5-4-261123", "glm-5-3-flash-260828", "glm-5-2-260617",
    "kimi-k3-1-pro-261024", "doubao-smart-router-250928", "qwen3-32b-20250429",
]

msgs = [{"role": "user", "content": "用一句话说明什么是氧化还原反应。"}]
print("%-40s %s" % ("模型", "结果"))
for m in CAND:
    p = {"model": m, "messages": msgs, "max_tokens": 120, "temperature": 0.6 if m.startswith("kimi") else 0.3,
         "thinking": {"type": "disabled"}}
    req = urllib.request.Request(config.BASE_URL + "/chat/completions", json.dumps(p).encode(),
                                 {"Content-Type": "application/json",
                                  "Authorization": "Bearer " + config.API_KEY}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
        txt = (d["choices"][0]["message"].get("content") or "").strip().replace("\n", " ")
        u = d.get("usage", {})
        print("%-40s OK  %s token | %s" % (m, u.get("total_tokens"), txt[:40]))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        try:
            code = json.loads(body)["error"]["code"]
        except Exception:
            code = body[:40]
        print("%-40s 失败 %s %s" % (m, e.code, code))
    except Exception as e:
        print("%-40s 失败 %s" % (m, e))
