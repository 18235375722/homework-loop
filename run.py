"""启动入口：python run.py

本机跑用默认 8000 端口；云平台上会自动读 PORT 环境变量。
"""

import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("server.app:app", host="0.0.0.0", port=port, log_level="warning")
