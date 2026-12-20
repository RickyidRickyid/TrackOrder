"""歌单解析：把「分享链接 / 纯数字 ID / 粘贴列表」变成有序曲目表。"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE = "https://music.163.com"


class PlaylistError(Exception):
    pass


def _request(url: str, referer: str = BASE + "/", cookie: str = "",
             timeout: int = 15, proxy: str = "") -> bytes:
    headers = {
        "User-Agent": UA,
        "Referer": referer,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if cookie:
        headers["Cookie"] = cookie
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))  # 直连，别被系统代理劫持
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers=headers)
    last = None
    for attempt in range(3):
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (403, 404):
                break
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(0.6 * (attempt + 1))
    raise PlaylistError(f"网络请求失败：{last}")


def _follow_short(url: str, cookie: str, proxy: str) -> str:
    """163cn.tv / url.cn 短链，取一次跳转后的真实地址。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy} if proxy else {})]
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=15) as r:
            return r.geturl()
    except Exception as e:  # noqa: BLE001
        raise PlaylistError(f"短链展开失败：{e}")


def resolve_id(text: str, cookie: str = "", proxy: str = "") -> str:
    text = (text or "").strip()
    if not text:
        raise PlaylistError("请输入歌单链接或歌单 ID")
    if re.search(r"(163cn\.tv|url\.cn|t\.cn)/", text):
        text = _follow_short(text.strip(), cookie, proxy)
    m = (re.search(r"[?&#]id=(\d+)", text)
         or re.search(r"/playlist/(\d+)", text)
         or re.search(r"^\s*(\d{5,})\s*$", text))
    if not m:
        raise PlaylistError("没从输入里认出歌单 ID。支持：music.163.com/playlist?id=xxx、"
                            "163cn.tv 短链、或直接粘贴歌单 ID")
    return m.group(1)


def _song_from_track(t: dict) -> dict:
    ar = t.get("ar") or t.get("artists") or []
    al = t.get("al") or t.get("album") or {}
    return {
        "sid": t.get("id"),
        "title": t.get("name") or "",
        "artists": [a.get("name", "") for a in ar if a.get("name")],
        "album": al.get("name") or "",
        "duration": int((t.get("dt") or t.get("duration") or 0) / 1000),
        "fee": t.get("fee", 0),
    }


def fetch(link: str, cookie: str = "", proxy: str = "",
          progress=None) -> dict:
    pid = resolve_id(link, cookie, proxy)
    if progress:
        progress(f"歌单 ID {pid}，正在读取…")

    raw = _request(f"{BASE}/api/v6/playlist/detail?id={pid}&n=1000&s=8", cookie=cookie, proxy=proxy)
    try:
        j = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        raise PlaylistError("接口返回的不是 JSON，可能被风控或需要登录")
    code = j.get("code")
    pl = j.get("playlist") or {}
    if code not in (200, None) or not pl:
        if code == 404 or code == -404:
            raise PlaylistError(f"歌单 {pid} 不存在或已删除")
        raise PlaylistError(f"接口返回 code={code}，该歌单可能已设为私密，"
                            f"请把浏览器里的 Cookie 填进设置后再试")

    name = pl.get("name") or f"歌单 {pid}"
    creator = (pl.get("creator") or {}).get("nickname") or ""
    cover = pl.get("coverImgUrl") or ""
    desc = (pl.get("description") or "").strip()
    track_ids = [t.get("id") for t in (pl.get("trackIds") or []) if t.get("id")]
    tracks = [_song_from_track(t) for t in (pl.get("tracks") or [])]

    if progress:
        progress(f"《{name}》共 {len(track_ids) or len(tracks)} 首，正在补全曲目信息…")

    # 大歌单接口只回前若干首，按 trackIds 顺序补齐
    if track_ids:
        known = {t["sid"]: t for t in tracks}
        need = [i for i in track_ids if i not in known]
        for i in range(0, len(need), 200):
            chunk = need[i:i + 200]
            q = urllib.parse.quote(json.dumps(chunk, separators=(",", ":")))
            try:
                detail = json.loads(_request(f"{BASE}/api/song/detail?ids={q}",
                                             cookie=cookie, proxy=proxy).decode("utf-8", "replace"))
            except PlaylistError:
                continue
            for s in detail.get("songs") or []:
                known[s.get("id")] = _song_from_track(s)
            if progress:
                progress(f"补全曲目信息 {min(i + 200, len(need))}/{len(need)}…")
        ordered = [known.get(i) for i in track_ids]
        ordered = [t for t in ordered if t]
        if len(ordered) < len(track_ids):
            # 个别曲目被下架，用占位保持序号语义
            filled = []
            for i, tid in enumerate(track_ids):
                filled.append(known.get(tid) or {"sid": tid, "title": f"(已下架 {tid})",
                                                 "artists": [], "album": "",
                                                 "duration": 0, "fee": 0, "removed": True})
            ordered = filled
        tracks = ordered

    if not tracks:
        raise PlaylistError("接口没返回曲目，可能是私密歌单。请在设置里填入 Cookie（MUSIC_U=…）后重试")

    for i, t in enumerate(tracks):
        t["idx"] = i + 1

    return {
        "id": pid,
        "name": name,
        "creator": creator,
        "cover": cover,
        "desc": desc,
        "count": len(tracks),
        "source": "api",
        "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tracks": tracks,
    }


def parse_manual(text: str) -> dict:
    """粘贴模式：每行 `序号. 歌名 - 艺人` / `艺人 - 歌名` / 纯歌名。"""
    lines = [l.strip() for l in (text or "").splitlines()]
    tracks = []
    for line in lines:
        if not line:
            continue
        raw = line
        line = re.sub(r"^\s*\d{1,4}[.、)\)]\s*", "", line)
        title, artists = line, []
        if " - " in line:
            left, right = line.split(" - ", 1)
            title, artists = right, [a.strip() for a in left.split(",") if a.strip()]
        elif "-" in line:
            left, right = line.split("-", 1)
            title, artists = right, [a.strip() for a in left.split(",") if a.strip()]
        tracks.append({
            "sid": None, "title": title.strip(), "artists": artists, "album": "",
            "duration": 0, "fee": 0, "idx": len(tracks) + 1, "manual": raw,
        })
    if not tracks:
        raise PlaylistError("粘贴内容里没有识别到曲目行")
    return {
        "id": "manual", "name": "手动粘贴的歌单", "creator": "本地输入", "cover": "",
        "desc": "", "count": len(tracks), "source": "manual",
        "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"), "tracks": tracks,
    }


if __name__ == "__main__":
    import sys
    r = fetch(sys.argv[1] if len(sys.argv) > 1 else "https://music.163.com/playlist?id=24381616",
              progress=print)
    print(r["name"], r["creator"], r["count"])
    for t in r["tracks"][:5]:
        print(t["idx"], t["title"], t["artists"])
