"""本地曲库扫描：把目录里的音频（含未解密的 .ncm）建成索引。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, asdict

from . import ncm
from .tags import read_tags, parse_filename

AUDIO_EXTS = {".mp3", ".flac", ".m4a", ".wav", ".ape", ".ogg", ".aac", ".wma", ".opus"}
LOSSY = {".mp3", ".m4a", ".aac", ".ogg", ".wma", ".opus"}
SKIP_DIRS = {"$recycle.bin", "system volume information", ".git", "node_modules", "__pycache__"}


@dataclass
class Track:
    uid: str
    path: str
    dir: str
    name: str
    ext: str
    kind: str            # audio | ncm
    title: str = ""
    artists: list[str] = field(default_factory=list)
    album: str = ""
    size: int = 0
    mtime: float = 0.0
    lrc: str = ""
    dup: int = 0         # 同曲重复计数（0 = 唯一）
    src: str = "filename"  # filename | tag | ncm

    def to_dict(self) -> dict:
        d = asdict(self)
        d["size_mb"] = round(self.size / 1048576, 2)
        return d


def split_artists(s: str) -> list[str]:
    if not s:
        return []
    # 只按半角逗号/斜杠/& 切（网易云多艺人就是逗号连接）；
    # 不切「、」「，」——日文曲名和艺人名里常带这两个，切了反而错。
    parts = re.split(r"[/,&;]| feat\.? | ft\.? ", s, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def _walk(dirs: list[str]):
    seen = set()
    for root in dirs:
        root = os.path.abspath(root)
        if not os.path.isdir(root):
            continue
        for cur, subdirs, names in os.walk(root):
            subdirs[:] = [d for d in subdirs
                          if not d.startswith(".")
                          and d.lower() not in SKIP_DIRS
                          and not d.startswith("__trackorder")]
            for nm in names:
                ext = os.path.splitext(nm)[1].lower()
                if ext in AUDIO_EXTS or ext == ".ncm":
                    p = os.path.join(cur, nm)
                    rp = os.path.normcase(os.path.abspath(p))
                    if rp in seen:
                        continue
                    seen.add(rp)
                    yield p


def scan(dirs: list[str], read_tags_flag: bool = True,
         progress=None) -> list[Track]:
    paths = list(_walk(dirs))
    total = len(paths) or 1
    tracks: list[Track] = []
    lrc_index: dict[str, str] = {}

    for i, p in enumerate(paths):
        if progress and i % 20 == 0:
            progress(i, total, os.path.basename(p))
        ext = os.path.splitext(p)[1].lower()
        try:
            st = os.stat(p)
        except OSError:
            continue
        kind = "ncm" if ext == ".ncm" else "audio"
        title, artist_text = parse_filename(p)
        artists = split_artists(artist_text)
        album = ""
        src = "filename"

        if kind == "ncm":
            try:
                ok, meta = ncm.probe(p)
                if ok and meta.title:
                    title = meta.title
                    artists = meta.artists or artists
                    album = meta.album
                    src = "ncm"
            except Exception:
                pass
        elif read_tags_flag:
            tags = read_tags(p)
            if tags.get("title"):
                title = tags["title"]
                src = "tag"
            if tags.get("artist"):
                artists = split_artists(tags["artist"]) or artists
            album = tags.get("album") or ""

        tracks.append(Track(
            uid=f"f{len(tracks)}", path=p, dir=os.path.dirname(p),
            name=os.path.basename(p), ext=ext, kind=kind,
            title=title or os.path.splitext(os.path.basename(p))[0],
            artists=artists, album=album, size=st.st_size, mtime=st.st_mtime, src=src,
        ))
        lrc_index.setdefault(os.path.splitext(os.path.basename(p))[0].lower() + "|" + os.path.dirname(p), p)

    # 配对同名 .lrc
    for t in tracks:
        base = os.path.splitext(t.name)[0]
        for cand in (".lrc", ".LRC"):
            lp = os.path.join(t.dir, base + cand)
            if os.path.exists(lp):
                t.lrc = lp
                break

    # 同曲重复（同标题+同艺人，格式不同）
    keys: dict[tuple, list[Track]] = {}
    for t in tracks:
        keys.setdefault((t.title.lower(), ",".join(sorted(a.lower() for a in t.artists))), []).append(t)
    for group in keys.values():
        if len(group) > 1:
            # 无损优先，其次体积大的
            group.sort(key=lambda x: (x.kind == "ncm", x.ext in LOSSY, -x.size))
            for i, t in enumerate(group):
                t.dup = i + 1

    if progress:
        progress(total, total, "完成")
    return tracks


if __name__ == "__main__":
    import sys, json
    ts = scan(sys.argv[1:] or [r"D:\数据\music"])
    print(len(ts), "files")
    for t in ts[:5]:
        print(json.dumps(t.to_dict(), ensure_ascii=False))
