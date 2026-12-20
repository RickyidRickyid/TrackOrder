"""轻量音频标签读取：FLAC(Vorbis Comment) / MP3(ID3v2 + ID3v1)。

不依赖 mutagen 之类的第三方库，只读文件头部，几万首也能秒级扫完。
读不到标签时返回空字段，由上层回退到文件名解析。
"""

from __future__ import annotations

import os
import struct

TEXT_KEYS = {
    "title": ("TITLE", "TIT2"),
    "artist": ("ARTIST", "TPE1"),
    "album": ("ALBUM", "TALB"),
    "track": ("TRACKNUMBER", "TRCK"),
}


def _decode(raw: bytes, enc: int) -> str:
    try:
        if enc == 0:
            return raw.decode("latin-1", "replace").strip("\x00").strip()
        if enc == 1:
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                return raw.decode("utf-16", "replace").strip("\x00").strip()
            return raw.decode("utf-16-le", "replace").strip("\x00").strip()
        if enc == 2:
            return raw.decode("utf-16-be", "replace").strip("\x00").strip()
        return raw.decode("utf-8", "replace").strip("\x00").strip()
    except Exception:
        return ""


def _read_flac(f) -> dict:
    head = f.read(4)
    if head != b"fLaC":
        return {}
    out = {}
    while True:
        hdr = f.read(4)
        if len(hdr) < 4:
            break
        is_last = hdr[0] & 0x80
        btype = hdr[0] & 0x7F
        blen = int.from_bytes(hdr[1:4], "big")
        if btype == 4:
            data = f.read(blen)
            try:
                pos = 0
                vlen = struct.unpack_from("<I", data, pos)[0]
                pos += 4 + vlen
                cnt = struct.unpack_from("<I", data, pos)[0]
                pos += 4
                for _ in range(min(cnt, 200)):
                    klen = struct.unpack_from("<I", data, pos)[0]
                    pos += 4
                    kv = data[pos:pos + klen]
                    pos += klen
                    if b"=" in kv:
                        k, v = kv.split(b"=", 1)
                        key = k.decode("utf-8", "replace").upper()
                        val = v.decode("utf-8", "replace").strip()
                        if key == "TITLE":
                            out["title"] = val
                        elif key in ("ARTIST", "ALBUMARTIST"):
                            out.setdefault("artist", val)
                        elif key == "ALBUM":
                            out["album"] = val
                        elif key == "TRACKNUMBER":
                            out["track"] = val
            except Exception:
                pass
        else:
            f.seek(blen, 1)
        if is_last:
            break
    return out


def _syncsafe(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _read_id3v2(f) -> dict:
    head = f.read(10)
    if len(head) < 10 or head[:3] != b"ID3":
        return {}
    ver = head[3]
    flags = head[5]
    size = _syncsafe(head[6:10])
    body = f.read(min(size, 4 * 1024 * 1024))
    out = {}
    pos = 0
    if flags & 0x40 and ver >= 3:  # 扩展头
        if ver == 3:
            ext = struct.unpack_from(">I", body, 0)[0]
            pos = 4 + ext
        else:
            pos = _syncsafe(body[0:4])
    while pos + 10 <= len(body):
        fid = body[pos:pos + 4]
        if not fid.strip(b"\x00") or not all(48 <= c <= 90 or 48 <= c <= 57 for c in fid):
            break
        if ver == 4:
            fsize = _syncsafe(body[pos + 4:pos + 8])
        else:
            fsize = struct.unpack_from(">I", body, pos + 4)[0]
        if fsize <= 0 or pos + 10 + fsize > len(body):
            break
        payload = body[pos + 10:pos + 10 + fsize]
        pos += 10 + fsize
        if not payload:
            continue
        enc = payload[0]
        text = _decode(payload[1:], enc)
        if fid == b"TIT2":
            out["title"] = text
        elif fid == b"TPE1":
            out["artist"] = text
        elif fid == b"TALB":
            out["album"] = text
        elif fid == b"TRCK":
            out["track"] = text
        if len(out) >= 4:
            break
    return out


def _read_id3v1(f) -> dict:
    try:
        f.seek(0, 2)
        if f.tell() > 128:
            f.seek(-128, 2)
            tag = f.read(128)
            if tag[:3] == b"TAG":
                def dec(b):
                    b = b.rstrip(b"\x00").rstrip()
                    for enc in ("utf-8", "gbk", "latin-1"):
                        try:
                            return b.decode(enc).strip()
                        except Exception:
                            continue
                    return ""
                return {"title": dec(tag[3:33]), "artist": dec(tag[33:63]),
                        "album": dec(tag[63:93]), "track": ""}
    except OSError:
        pass
    return {}


def read_tags(path: str) -> dict:
    """返回 {'title','artist','album','track'}，缺失字段为 ''。"""
    try:
        with open(path, "rb") as f:
            head = f.read(4)
            f.seek(0)
            if head == b"fLaC":
                return _read_flac(f)
            if head[:3] == b"ID3":
                tags = _read_id3v2(f)
                f.seek(0)
                v1 = _read_id3v1(f)
                for k, v in v1.items():
                    tags.setdefault(k, v)
                return {k: (tags.get(k) or "") for k in ("title", "artist", "album", "track")}
            f.seek(0)
            v1 = _read_id3v1(f)
            return {k: (v1.get(k) or "") for k in ("title", "artist", "album", "track")}
    except OSError:
        return {"title": "", "artist": "", "album": "", "track": ""}


def parse_filename(path: str) -> tuple[str, str]:
    """网易云下载命名是 `<艺人,艺人> - <歌名>.<ext>`，按第一个 ' - ' 切。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        return t.strip(), a.strip()
    return stem.strip(), ""


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        print(os.path.basename(p), read_tags(p), parse_filename(p))
