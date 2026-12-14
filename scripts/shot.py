# -*- coding: utf-8 -*-
"""headless Edge + CDP 截图，可选先注入 cookie、再执行一段 JS。
用法: python scripts/shot.py <url> <out.png> [cookie_value] [js] [w] [h]
"""
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not Path(EDGE).exists():
    alt = Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
    EDGE = str(alt) if alt.exists() else EDGE

PORT = 9333


def http(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10) as r:
        return json.loads(r.read().decode())


def main():
    url = sys.argv[1]
    out = Path(sys.argv[2]).resolve()
    cookie = sys.argv[3] if len(sys.argv) > 3 else ""
    js = sys.argv[4] if len(sys.argv) > 4 else ""
    w = int(sys.argv[5]) if len(sys.argv) > 5 else 1400
    h = int(sys.argv[6]) if len(sys.argv) > 6 else 1000

    proc = subprocess.Popen([
        EDGE, "--headless=new", f"--remote-debugging-port={PORT}",
        f"--user-data-dir={Path(out).parent / 'edgeprof'}",
        "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
        "--disable-gpu", "--hide-scrollbars", f"--window-size={w},{h}", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    ws_url = ""
    for _ in range(60):
        try:
            tabs = http("/json/list")
            page = [t for t in tabs if t.get("type") == "page"]
            if page:
                ws_url = page[0]["webSocketDebuggerUrl"]
                break
        except Exception:
            pass
        time.sleep(0.4)
    if not ws_url:
        print("no devtools endpoint")
        proc.terminate()
        return 2

    ws = websocket.create_connection(ws_url, timeout=60)
    seq = [0]

    def call(method, **params):
        seq[0] += 1
        ws.send(json.dumps({"id": seq[0], "method": method, "params": params}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == seq[0]:
                return msg

    call("Page.enable")
    call("Runtime.enable")
    call("Emulation.setDeviceMetricsOverride", width=w, height=h,
         deviceScaleFactor=1, mobile=False)
    if cookie:
        host = url.split("//")[1].split("/")[0].split(":")[0]
        call("Network.enable")
        call("Network.setCookie", name="sid", value=cookie, domain=host, path="/")
    call("Page.navigate", url=url)
    time.sleep(3.0)
    if js:
        r = call("Runtime.evaluate", expression=js, awaitPromise=True, returnByValue=True)
        print("js:", json.dumps(r.get("result", {}), ensure_ascii=False)[:400])
        time.sleep(1.6)
    shot = call("Page.captureScreenshot", format="png")
    data = shot["result"]["data"]
    out.write_bytes(base64.b64decode(data))
    print("saved", out, out.stat().st_size, "bytes")
    ws.close()
    proc.terminate()
    return 0


sys.exit(main())