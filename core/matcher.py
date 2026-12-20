"""歌单曲目 ↔ 本地文件 的模糊匹配。

文件名是 `<艺人> - <歌名>`，但歌单里的艺人顺序、标点、feat. 写法经常不一致，
所以走三重比较：归一化精确匹配 → 二元组 Dice 相似度 → difflib 兜底。
用倒排索引先粗筛候选，1268 首 × 828 个文件也在 1 秒内排完。
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

AUTO = 0.86     # 直接采信
WEAK = 0.62     # 低置信，标黄让人工确认


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"[\W_]+", "", s)
    return s


def bigrams(s: str) -> set[str]:
    if not s:
        return set()
    if len(s) == 1:
        return {s}
    return {s[i:i + 2] for i in range(len(s) - 1)}


def dice(a: str, b: str) -> float:
    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    return 2 * len(A & B) / (len(A) + len(B))


def _infl(d: float, a: str, b: str) -> float:
    return 0.7 * d + 0.3 * SequenceMatcher(None, a, b, autojunk=False).ratio()


def title_score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    d = dice(a, b)
    if d >= 0.45:
        return _infl(d, a, b)
    return d


def artist_score(pool: list[str], target: list[str]) -> float:
    if not target:
        return 0.55          # 文件没有艺人信息，中性处理
    if not pool:
        return 0.72          # 歌单条目没有艺人信息
    best = 0.0
    pn = [norm(x) for x in pool if x]
    tn = [norm(x) for x in target if x]
    for t in tn:
        for p in pn:
            if not t or not p:
                continue
            if t == p:
                return 1.0
            d = dice(t, p)
            if d > 0.55:
                best = max(best, _infl(d, t, p) * 0.95)
    return best


class Index:
    def __init__(self, tracks):
        self.tracks = tracks
        self.by_title: dict[str, list[int]] = {}
        self.gram: dict[str, list[int]] = {}
        self.ntitle = []
        self.nartist = []
        for i, t in enumerate(tracks):
            nt = norm(t.title)
            self.ntitle.append(nt)
            self.nartist.append([norm(a) for a in t.artists if a])
            self.by_title.setdefault(nt, []).append(i)
            for g in bigrams(nt):
                self.gram.setdefault(g, []).append(i)

    def candidates(self, ntitle: str, limit: int = 60) -> list[int]:
        if ntitle in self.by_title:
            exact = set(self.by_title[ntitle])
        else:
            exact = set()
        hits: dict[int, int] = {}
        for g in bigrams(ntitle):
            for i in self.gram.get(g, ()):  # noqa: E1136
                hits[i] = hits.get(i, 0) + 1
        top = sorted(hits.items(), key=lambda kv: -kv[1])[:limit]
        out = list(exact)
        for i, _c in top:
            if i not in exact:
                out.append(i)
        return out


def score(entry: dict, track, idx: Index, i: int) -> float:
    ts = title_score(norm(entry.get("title", "")), idx.ntitle[i])
    if ts == 0:
        return 0.0
    as_ = artist_score(entry.get("artists") or [], track.artists)
    s = 0.72 * ts + 0.28 * as_
    if ts >= 0.995 and as_ >= 0.995:
        s = 1.0
    # 同一首歌同时存在 .ncm 与解密后的文件时，优先用解密后的无损文件
    if getattr(track, "kind", "") == "ncm":
        s -= 0.02
    elif getattr(track, "ext", "") in (".mp3", ".m4a", ".aac", ".ogg", ".wma", ".opus"):
        s -= 0.005
    return max(0.0, s)


def match(entries: list[dict], tracks: list, manual: dict | None = None) -> dict:
    """
    manual: {曲目序号: uid 或 None}，用于界面上的手工改绑/解除绑定。
    返回 {rows, extra, stats}
    """
    manual = manual or {}
    idx = Index(tracks)
    uid_to_i = {t.uid: i for i, t in enumerate(tracks)}
    used: set[str] = set()

    # 先处理手工指定，避免被自动匹配抢走
    rows = []
    for e in entries:
        row = {"i": e["idx"], "entry": e, "uid": "", "score": 0.0,
               "status": "missing", "candidates": [], "pinned": False}
        m = manual.get(e["idx"], "__none__")
        if m != "__none__":
            if m and m in uid_to_i and m not in used:
                row["uid"] = m
                row["score"] = 1.0
                row["status"] = "pinned"
                row["pinned"] = True
                used.add(m)
            elif m is None:
                row["status"] = "ignored"
                row["pinned"] = True
            rows.append(row)
        else:
            rows.append(row)

    pairs = []
    for row in rows:
        if row["pinned"]:
            continue
        e = row["entry"]
        cand = idx.candidates(norm(e.get("title", "")))
        scored = []
        for i in cand:
            t = tracks[i]
            if t.uid in used:
                continue
            s = score(e, t, idx, i)
            if s >= WEAK:
                scored.append((s, t.uid))
        scored.sort(key=lambda x: -x[0])
        row["candidates"] = [{"uid": u, "score": round(s, 3)} for s, u in scored[:6]]
        for s, u in scored[:3]:
            pairs.append((s, row, u))

    pairs.sort(key=lambda x: -x[0])
    for s, row, uid in pairs:
        if row["uid"] or uid in used:
            continue
        row["uid"] = uid
        row["score"] = round(s, 3)
        row["status"] = "matched" if s >= AUTO else "weak"
        used.add(uid)

    # 歌单内重复曲目：同一首歌出现两次但本地只有一个文件
    seen_sid = {}
    for row in rows:
        sid = row["entry"].get("sid")
        if sid and row["status"] != "missing":
            if sid in seen_sid:
                row["status"] = "dupe"
                row["note"] = f"与第 {seen_sid[sid]} 首重复，本地只有一份文件"
                used.discard(row["uid"])
                row["uid"] = ""
            else:
                seen_sid[sid] = row["i"]

    extra = [t for t in tracks if t.uid not in used]
    stats = {
        "total": len(rows),
        "matched": sum(1 for r in rows if r["status"] in ("matched", "pinned")),
        "weak": sum(1 for r in rows if r["status"] == "weak"),
        "missing": sum(1 for r in rows if r["status"] == "missing"),
        "dupe": sum(1 for r in rows if r["status"] == "dupe"),
        "ignored": sum(1 for r in rows if r["status"] == "ignored"),
        "extra": len(extra),
        "files": len(tracks),
    }
    return {"rows": rows, "extra": [t.uid for t in extra], "stats": stats}
