"""生成访问二维码。地址会自动从 cf.err 里取当前隧道，也可以直接用参数指定。

用法：
    python scripts/make_qr.py                       # 自动取当前隧道地址
    python scripts/make_qr.py https://xxx.com       # 指定地址
"""
import sys
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RED = "#c8342b"
DARK = "#1f2328"
GRAY = "#8a8f98"


def current_url():
    import re

    # Cloudflare 快速隧道（cf.err / cf.log 里都可能有）
    for name in ("cf.err", "cf.log"):
        log = ROOT / name
        if log.exists():
            hits = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", log.read_text(errors="ignore"))
            if hits:
                return hits[-1]
    # cpolar 隧道（备用线路）
    log = ROOT / "cp.log"
    if log.exists():
        hits = re.findall(r"Tunnel established at (https://\S+?)[\"\s]", log.read_text(errors="ignore"))
        if hits:
            return hits[-1]
    return "http://192.168.1.4:8000"


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else current_url()
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=14, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color=DARK, back_color="white").convert("RGB")
    img.save(ROOT / "二维码.png")

    W = img.size[0]
    canvas = Image.new("RGB", (W, W + 168), "white")
    canvas.paste(img, (0, 0))
    d = ImageDraw.Draw(canvas)
    title = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 36)
    small = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 21)
    tiny = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 19)

    text = "扫码进入 · 知芽"
    d.text(((W - d.textlength(text, font=title)) / 2, W + 20), text, fill=RED, font=title)
    short = url.replace("https://", "")
    d.text(((W - d.textlength(short, font=small)) / 2, W + 78), short, fill=GRAY, font=small)
    tip = "服务部署在云端，随时可访问"
    d.text(((W - d.textlength(tip, font=tiny)) / 2, W + 114), tip, fill=GRAY, font=tiny)
    canvas.save(ROOT / "二维码-带标题.png")
    print("地址：" + url)


if __name__ == "__main__":
    main()
