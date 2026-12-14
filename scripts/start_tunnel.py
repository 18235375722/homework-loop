"""一键起服务 + 隧道，打印公网地址。参数：cf / cp"""
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CF = Path(r"C:\Users\18235\AppData\Local\Programs\cloudflared\cloudflared.exe")
CPOLAR = ROOT / "tools" / "cpolar" / "cpolar.exe"


def http_code(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except Exception:
        return None


def wait_health(sec=25):
    for _ in range(sec * 2):
        if http_code("http://127.0.0.1:8000/api/health") == 200:
            return True
        time.sleep(0.5)
    return False


def ensure_server():
    if wait_health(3):
        print("本地服务已在运行")
        return True
    print("启动本地服务…")
    env = dict(os.environ, OPEN_BROWSER="0")
    subprocess.Popen(
        [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "server.app"],
        cwd=str(ROOT), env=env,
        stdout=open(ROOT / "srv.log", "w"), stderr=open(ROOT / "srv.err", "w"),
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if wait_health():
        print("服务就绪")
        return True
    print("服务没起来，看 srv.err")
    return False


def grab(log, pattern, sec=30):
    f = ROOT / log
    for _ in range(sec):
        if f.exists():
            m = re.findall(pattern, f.read_text(errors="ignore"))
            if m:
                return m[-1] if isinstance(m[-1], str) else m[-1][0]
        time.sleep(1)
    return None


def try_cloudflare():
    for log in ("cf.log", "cf.err"):
        (ROOT / log).unlink(missing_ok=True)
    subprocess.Popen([str(CF), "tunnel", "--url", "http://127.0.0.1:8000",
                      "--protocol", "http2", "--no-autoupdate", "--logfile", "cf.log"],
                     cwd=str(ROOT), creationflags=subprocess.CREATE_NO_WINDOW)
    return grab("cf.log", r"https://[a-z0-9-]+\.trycloudflare\.com", 25)


def try_cpolar():
    for log in ("cp.log",):
        (ROOT / log).unlink(missing_ok=True)
    subprocess.Popen([str(CPOLAR), "http", "8000", "--region=cn", "--log=stdout"],
                     cwd=str(ROOT), creationflags=subprocess.CREATE_NO_WINDOW,
                     stdout=open(ROOT / "cp.log", "w"), stderr=open(ROOT / "cp.err", "w"))
    return grab("cp.log", r"Tunnel established at (https://\S+?)[\"\s]", 35)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "auto"
    if not ensure_server():
        return 1
    url = None
    if mode in ("auto", "cf"):
        url = try_cloudflare()
        print("Cloudflare: " + (url or "无"))
    if not url and mode in ("auto", "cp"):
        url = try_cpolar()
        print("cpolar: " + (url or "无"))
    if not url:
        print("两条线路都没拿到地址")
        return 1
    print("URL=" + url)
    print("公网自检=" + str(code))
    try:
        subprocess.run(["pwsh", "-NoProfile", "-Command", f'Set-Clipboard "{url}"'], timeout=15)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
