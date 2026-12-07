"""一键开外网访问（内网穿透）

双击 外网访问.bat 就会跑这个脚本，做的事情：
  1. 检查本机服务是否在 8000 端口跑着，没跑就顺手拉起来；
  2. 检查有没有配过 cpolar 的 authtoken，没有就提示你粘贴一次（只问一次）；
  3. 用 cpolar 把 http://127.0.0.1:8000 映射到公网，把公网地址打印出来并自动打开浏览器。

cpolar 免费版的公网地址是随机的，重启一次会变；上课前跑一次、把地址发给学生就行。
"""
import os
import re
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # 项目根目录
CPOLAR = Path(__file__).resolve().parent / "cpolar" / "cpolar.exe"
TOKEN_FILE = Path(__file__).resolve().parent / "cpolar_token.txt"
PORT = 8000


def say(msg=""):
    print(msg, flush=True)


def port_open(host="127.0.0.1", port=PORT) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def ensure_server():
    """本机服务没开就开一个（后台窗口），等它就绪。"""
    if port_open():
        say(f"[1/3] 本机服务已在运行：http://127.0.0.1:{PORT}")
        return True

    say(f"[1/3] 本机服务没在跑，正在启动…")
    bat = ROOT / "启动服务.bat"
    if bat.exists():
        subprocess.Popen(["cmd", "/c", "start", "", str(bat)], cwd=str(ROOT))
    else:
        subprocess.Popen(
            [sys.executable, "-m", "server.app"], cwd=str(ROOT),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
    for _ in range(40):
        time.sleep(0.5)
        if port_open():
            say("      服务已就绪")
            return True
    say("      服务没起来，请先双击 启动服务.bat，看到“已启动”后再运行本程序。")
    return False


def read_token() -> str:
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    return ""


def ask_token() -> str:
    say()
    say("=" * 62)
    say("  第一次使用要填一个 cpolar 的 authtoken（免费，只需一次）")
    say()
    say("  1) 打开 https://www.cpolar.com/ 注册一个账号（邮箱即可）")
    say("  2) 登录后打开 https://dashboard.cpolar.com/auth")
    say("  3) 复制页面上的 Authtoken，粘贴到下面回车")
    say("=" * 62)
    while True:
        tok = input("\n把 authtoken 粘贴到这里：").strip()
        if tok:
            return tok
        say("没读到内容，再试一次（直接粘贴，然后回车）。")


def save_token(tok: str):
    TOKEN_FILE.write_text(tok, encoding="utf-8")
    subprocess.run([str(CPOLAR), "authtoken", tok], cwd=str(ROOT),
                   capture_output=True, text=True)


def to_clipboard(text: str):
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", f'Set-Clipboard -Value "{text}"'],
            capture_output=True,
        )
    except Exception:
        pass


def main():
    if not CPOLAR.exists():
        say(f"找不到 {CPOLAR}，请确认 tools/cpolar/cpolar.exe 还在。")
        return 1

    if not ensure_server():
        return 1

    tok = read_token()
    if not tok:
        tok = ask_token()
        save_token(tok)
        say("[2/3] authtoken 已保存，下次不用再填")
    else:
        say("[2/3] 已读到 authtoken")
        subprocess.run([str(CPOLAR), "authtoken", tok], cwd=str(ROOT),
                       capture_output=True, text=True)

    say("[3/3] 正在建立公网通道…（第一次要 5~15 秒）\n")
    proc = subprocess.Popen(
        # --region=cn 必须带：免费版不能用国外节点，会报「该地区不在用户允许范围内」
        # --log=stdout 让 cpolar 把 "Tunnel established at https://…" 打到标准输出，好抓地址
        [str(CPOLAR), "http", str(PORT), "--region=cn", "--log=stdout"], cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

    urls, deadline = [], time.time() + 60
    try:
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                # cpolar 的调试日志很长，只把关键几行显示给人看
                if "Tunnel established" in line or "error" in line.lower() or "错误" in line:
                    print("   " + line, flush=True)

            if "authToken auth failed" in line:
                say("\n提示：authtoken 无效或过期。删除 tools\\cpolar_token.txt 后重跑一次，重新粘贴。")
                time.sleep(3)
                return 1

            if "不在用户允许范围内" in line or "not in allowed region" in line.lower():
                say("\n提示：节点地区没有权限，把 --region=cn 改成 --region=cn_vip 再试。")
                time.sleep(3)
                return 1

            # 只认 "Tunnel established at <url>" 这一句里的地址
            m = re.search(r"Tunnel established at (https?://\S+)", line)
            if m:
                u = m.group(1).rstrip('"').rstrip("\\")
                if u not in urls:
                    urls.append(u)
                if u.startswith("https://"):
                    break

            if time.time() > deadline:
                break

        if not urls:
            say("\n没有拿到公网地址。把上面的输出发我，我看看是哪一步卡住了。")
            input("\n按回车退出…")
            return 1

        public = next((u for u in urls if u.startswith("https://")), urls[0])
        to_clipboard(public)

        say()
        say("=" * 62)
        say("  外网地址已就绪，发给学生就能打开：")
        for u in urls:
            say("    " + u)
        say()
        say("  已复制到剪贴板，直接粘到班级群里即可。")
        say("  这个窗口别关，关掉公网地址就失效了。")
        say("=" * 62)
        say()

        webbrowser.open(public)

        # 继续吃掉输出，让窗口保持运行；只在出事时提示
        for line in proc.stdout:
            low = line.lower()
            if "error" in low or "错误" in line or "reconnect" in low:
                print("   " + line.rstrip(), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            proc.terminate()
        except Exception:
            pass
        say("\n公网通道已关闭。")
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main())
