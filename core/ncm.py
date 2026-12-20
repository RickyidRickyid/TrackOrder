"""
NCM（网易云音乐加密音频）解密模块。

算法来源：从用户提供的 `网易云解密工具.exe` 反编译结果还原。
证据链（该 exe 为 Qt 静态链接的 x64 原生 PE，无壳）：
  * .rdata 0x0C43448 起为 Qt 元对象/控件名字符串：AudioDecryptClass、
    DecryptFactory、DecryptThread、sigDecrypt、checkBox_write163Key …
  * .rdata 0x0C44788 = b"\\x00CTENFDAM"（容器魔数）
  * .rdata 0x0C44798 = 32 字节连续常量：
        23 31 34 6c 6a 6b 5f 21 5c 5d 26 30 55 3c 27 28  -> b"#14ljk_!\\]&0U<'("   （元数据 AES-128 密钥）
        68 7a 48 52 41 6d 73 6f 35 6b 49 6e 62 61 78 57  -> b"hzHRAmso5kInbaxW"   （密钥盒 AES-128 密钥）
  * .rdata 0x0C44810 = {"musicName","format","artist","album","flac","image/jpeg","APIC"} 等元数据字段
本模块据此实现，等价于该 exe 的解密路径，不依赖任何外部程序或网络。

容器结构：
    "CTENFDAM" | 2B gap | u32 key_len | key_blob(xor 0x64) | u32 meta_len |
    meta_blob(xor 0x63) | u32 crc | 5B gap | u32 cover_len | cover | audio...
"""

from __future__ import annotations

import base64
import json
import os
import struct
from dataclasses import dataclass, field

from .aes import aes128_ecb_decrypt

META_KEY = bytes.fromhex("2331346c6a6b5f215c5d2630553c2728")  # b"#14ljk_!\\]&0U<'("
CORE_KEY = bytes.fromhex("687a4852416d736f356b496e62617857")  # b"hzHRAmso5kInbaxW"

MAGIC_NCM = b"CTENFDAM"
MAGIC_OLD = b"NETEASECLOUDMUSIC"

META_PREFIX = b"163 key(Don't modify):"
KEY_PREFIX = b"neteasecloudmusic"

AUDIO_EXTS = {".mp3", ".flac", ".m4a", ".wav", ".ape", ".ogg", ".aac", ".wma"}

# Windows 文件名非法字符换成全角，既合法又不丢信息（DECO*27 → DECO＊27）
_FULLWIDTH = str.maketrans({"<": "＜", ">": "＞", ":": "：", '"': "＂", "/": "／",
                            "\\": "＼", "|": "｜", "?": "？", "*": "＊"})
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}


def safe_name(base: str, limit: int = 110) -> str:
    """把元数据里的歌名/艺人变成合法的 Windows 文件名片段。"""
    s = base.translate(_FULLWIDTH)
    s = "".join(ch for ch in s if ord(ch) >= 32)
    s = s.strip(" .")
    if len(s) > limit:
        s = s[:limit].rstrip(" .")
    if s.split(".")[0].strip().lower() in _RESERVED:
        s = "_" + s
    return s or "track"


class NcmError(Exception):
    pass


@dataclass
class NcmMeta:
    title: str = ""
    artists: list[str] = field(default_factory=list)
    album: str = ""
    fmt: str = ""
    bitrate: int = 0
    duration: int = 0
    cover: bytes = b""
    raw: dict = field(default_factory=dict)

    @property
    def artist_text(self) -> str:
        return ",".join(self.artists)


def _build_keybox(key_data: bytes) -> bytes:
    """RC4-KSA 变体，产出 256 字节周期密钥流。"""
    key_box = list(range(256))
    c = 0
    last_byte = 0
    key_offset = 0
    klen = len(key_data)
    for i in range(256):
        swap = key_box[i]
        c = (swap + last_byte + key_data[key_offset]) & 0xFF
        key_offset += 1
        if key_offset >= klen:
            key_offset = 0
        key_box[i] = key_box[c]
        key_box[c] = swap
        last_byte = c
    stream = bytearray(256)
    for i in range(256):
        j = (i + 1) & 0xFF
        stream[i] = key_box[(key_box[j] + key_box[(key_box[j] + j) & 0xFF]) & 0xFF]
    return bytes(stream)


def _xor_stream(chunk: bytes, stream: bytes) -> bytes:
    """与 256 字节周期密钥流异或（大整数一次完成，避免逐字节 Python 循环）。"""
    n = len(chunk)
    reps = (n + 255) // 256
    pattern = (stream * reps)[:n]
    return (int.from_bytes(chunk, "big") ^ int.from_bytes(pattern, "big")).to_bytes(n, "big")


def _unique(path: str) -> str:
    """目标已存在就加 (2)(3)，绝不覆盖已有文件。"""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}") and n < 999:
        n += 1
    return f"{base} ({n}){ext}"


def _read_u32(f) -> int:
    b = f.read(4)
    if len(b) < 4:
        raise NcmError("文件被截断：读取长度字段失败")
    return struct.unpack("<I", b)[0]


def _parse_meta(blob: bytes) -> NcmMeta:
    meta = NcmMeta()
    if not blob:
        return meta
    data = bytes(b ^ 0x63 for b in blob)
    if data.startswith(META_PREFIX):
        data = data[len(META_PREFIX):]
    try:
        raw = base64.b64decode(data)
    except Exception:
        return meta
    try:
        plain = aes128_ecb_decrypt(raw, META_KEY)
    except Exception:
        return meta
    if plain.startswith(b"music:"):
        plain = plain[6:]
    try:
        j = json.loads(plain.decode("utf-8", "replace"))
    except Exception:
        return meta
    meta.raw = j
    meta.title = str(j.get("musicName") or "").strip()
    artists = j.get("artist") or []
    names = []
    for a in artists:
        if isinstance(a, (list, tuple)) and a:
            names.append(str(a[0]))
        elif isinstance(a, str):
            names.append(a)
    meta.artists = [n for n in names if n]
    meta.album = str(j.get("album") or "").strip()
    meta.fmt = str(j.get("format") or "").strip().lower()
    try:
        meta.bitrate = int(j.get("bitrate") or 0)
    except Exception:
        meta.bitrate = 0
    try:
        meta.duration = int(int(j.get("duration") or 0) / 1000)
    except Exception:
        meta.duration = 0
    return meta


def _sniff_format(head: bytes) -> str:
    if head[:4] == b"fLaC":
        return "flac"
    if head[:3] == b"ID3":
        return "mp3"
    if head[:2] == b"\xff\xfb" or head[:2] == b"\xff\xf3" or head[:2] == b"\xff\xf2":
        return "mp3"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"MAC ":
        return "ape"
    return ""


def probe(path: str, size: int = 8192) -> tuple[bool, NcmMeta]:
    """只读头部做快速探测：判断是否 NCM 并取出元数据（不解密整个音频）。"""
    with open(path, "rb") as f:
        magic = f.read(8)
        if magic not in (MAGIC_NCM, MAGIC_OLD):
            return False, NcmMeta()
        f.read(2)
        key_len = _read_u32(f)
        f.read(min(key_len, size))
        meta_len = _read_u32(f)
        if meta_len > 8 * 1024 * 1024:
            return True, NcmMeta()
        meta = _parse_meta(f.read(meta_len))
    return True, meta


def decrypt_file(src: str, dst: str | None = None, cover_path: str | None = None) -> dict:
    """
    解密单个 ncm。返回 {ok, src, dst, format, meta, bytes, error}。
    dst 为 None 时，输出到源目录同名 <artist> - <title>.<ext>。
    """
    result = {"ok": False, "src": src, "dst": "", "format": "", "meta": None,
              "bytes": 0, "error": ""}
    try:
        with open(src, "rb") as f:
            magic = f.read(8)
            if magic not in (MAGIC_NCM, MAGIC_OLD):
                raise NcmError("不是 NCM 文件（魔数不匹配）")
            f.read(2)
            key_len = _read_u32(f)
            key_blob = bytes(b ^ 0x64 for b in f.read(key_len))
            key_plain = aes128_ecb_decrypt(key_blob, CORE_KEY)
            if key_plain.startswith(KEY_PREFIX):
                key_plain = key_plain[len(KEY_PREFIX):]
            if not key_plain:
                raise NcmError("密钥盒解密失败（文件损坏或非标准 NCM）")
            stream = _build_keybox(key_plain)

            meta_len = _read_u32(f)
            meta = _parse_meta(f.read(meta_len)) if meta_len else NcmMeta()

            f.read(4)          # crc32
            f.read(5)          # gap
            cover_len = _read_u32(f)
            cover = f.read(cover_len) if 0 < cover_len < 32 * 1024 * 1024 else b""
            meta.cover = cover

            audio_off = f.tell()
            head = f.read(4096)
            fmt = _sniff_format(head) or meta.fmt or "mp3"
            if fmt not in AUDIO_EXTS and "." + fmt not in AUDIO_EXTS:
                fmt = meta.fmt or "mp3"

            if dst is None:
                base = f"{meta.artist_text} - {meta.title}" if meta.title else \
                    os.path.splitext(os.path.basename(src))[0]
                dst = os.path.join(os.path.dirname(src), f"{safe_name(base)}.{fmt}")
                dst = _unique(dst)

            os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
            tmp = dst + ".part"
            written = 0
            with open(tmp, "wb") as out:
                f.seek(audio_off)
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(_xor_stream(chunk, stream))
                    written += len(chunk)
            os.replace(tmp, dst)

            if cover and cover_path:
                with open(cover_path, "wb") as cf:
                    cf.write(cover)

            result.update(ok=True, dst=dst, format=fmt, meta=meta, bytes=written)
            return result
    except Exception as e:  # noqa: BLE001
        result["error"] = f"{type(e).__name__}: {e}"
        part = (dst or "") + ".part"
        if part and os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass
        return result


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        r = decrypt_file(p)
        if r["ok"]:
            m: NcmMeta = r["meta"]
            print(f"OK  {os.path.basename(r['dst'])}  [{r['format']} {r['bytes']//1024} KiB] "
                  f"{m.title} / {m.artist_text} / {m.album}")
        else:
            print("FAIL", p, r["error"])
