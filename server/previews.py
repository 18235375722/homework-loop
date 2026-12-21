"""按需生成卷面预览。调用者必须先检查当前用户的原图读取权限。"""
from functools import lru_cache
from io import BytesIO
from threading import Lock

from PIL import Image, ImageOps


# 单台小服务器串行解码，缓存仅存压缩后的缩略图，不写入磁盘。
_decoder = Lock()
SIZES = {"thumb": 144, "preview": 800}


def preview(path, size):
    meta = path.stat()
    with _decoder:
        return _resize(path, size, meta.st_mtime_ns, meta.st_size)


@lru_cache(maxsize=128)
def _resize(path, size, modified, length):
    edge = SIZES[size]
    with Image.open(path, formats=["JPEG","PNG","WEBP"]) as source:
        if source.width * source.height > 24_000_000:
            raise ValueError("超出预览尺寸")
        source.draft("RGB", (edge, edge))
        source.thumbnail((edge, edge), Image.Resampling.LANCZOS, reducing_gap=2)
        small = ImageOps.exif_transpose(source).convert("RGB")
        out = BytesIO()
        small.save(out, format="JPEG", quality=76 if size=="thumb" else 85)
        return out.getvalue()
