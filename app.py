"""曲序 TrackOrder —— 本地服务入口。

启动后会自动开一个 Edge/Chrome 的 app 窗口（没有地址栏那种），
也可以手动用浏览器访问 http://127.0.0.1:5117 。

    python app.py              正常启动
    python app.py --no-window  只起服务，不开窗口
    python app.py --port 5200  指定端口
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FROZEN = getattr(sys, "frozen", False)
ROOT = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
RES = getattr(sys, "_MEIPASS", ROOT)
if not FROZEN:
    sys.path.insert(0, ROOT)

from core import library, matcher, ncm, organizer, playlist  # noqa: E402

WEB = os.path.join(RES, "web")
DATA = os.path.join(ROOT, "data")
JOURNALS = os.path.join(DATA, "journals")
SETTINGS_FILE = os.path.join(DATA, "settings.json")
VERSION = "1.0.3"

DEFAULT_SETTINGS = {
    "dirs": [],
    "cookie": "",
    "proxy": "",
    "template": organizer.DEFAULT_TEMPLATE,
    "pad": 0,
    "target_mode": "gather",
    "target_dir": "",
    "conflict": "suffix",
    "rename_lrc": True,
    "include_ncm": True,
    "decrypt_threads": 4,
    "delete_src_after_decrypt": False,
    "use_cookie": False,
}


# ---------------------------------------------------------------- 设置 / 状态
def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s: dict):
    os.makedirs(DATA, exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(tmp, SETTINGS_FILE)


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.kind = ""
        self.running = False
        self.total = 0
        self.done = 0
        self.label = ""
        self.logs: list[dict] = []
        self.result = None
        self.started = 0.0
        self.finished = 0.0

    def reset(self, kind: str):
        with self.lock:
            self.kind = kind
            self.running = True
            self.total = 0
            self.done = 0
            self.label = ""
            self.logs = []
            self.result = None
            self.started = time.time()
            self.finished = 0.0

    def log(self, msg: str, level: str = "info"):
        with self.lock:
            self.logs.append({"t": time.strftime("%H:%M:%S"), "m": msg, "l": level})
            if len(self.logs) > 4000:
                del self.logs[:1000]

    def progress(self, done: int, total: int, label: str = ""):
        with self.lock:
            self.done, self.total, self.label = done, total, label

    def finish(self, result=None):
        with self.lock:
            self.running = False
            self.result = result
            self.finished = time.time()

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            return {
                "kind": self.kind, "running": self.running, "total": self.total,
                "done": self.done, "label": self.label,
                "logs": self.logs[since:], "log_count": len(self.logs),
                "result": self.result, "elapsed": round((self.finished or time.time()) - self.started, 1)
                if self.started else 0,
            }


class App:
    def __init__(self):
        self.settings = load_settings()
        self.playlist: dict | None = None
        self.tracks: list = []
        self.track_map: dict = {}
        self.rows: list = []
        self.match_stats: dict | None = None
        self.manual: dict = {}
        self.plan: dict | None = None
        self.scan_info: dict | None = None
        self.extra_ids = []
        self.job = Job()
        self.busy = threading.Lock()


    def reset_matches(self):
        self.rows = []
        self.manual = {}
        self.match_stats = None
        self.extra_ids = []
        self.plan = None


APP = App()


def norm_dirs(dirs) -> list[str]:
    """目录路径统一成 Windows 反斜杠形式，去重、去尾部斜杠。

    不这么做的话 D:/music 和 D:////music 会被当成两个目录，
    目录行的文件计数也会对不上（踩过）。
    """
    out = []
    for d in dirs or []:
        d = (d or "").strip().strip('"')
        if not d:
            continue
        d = os.path.normpath(os.path.expandvars(d))
        if d not in out:
            out.append(d)
    return out


def track_brief(t) -> dict:
    return {"uid": t.uid, "name": t.name, "dir": t.dir, "kind": t.kind, "ext": t.ext,
            "size_mb": round(t.size / 1048576, 2), "title": t.title,
            "artists": t.artists, "lrc": bool(t.lrc), "dup": t.dup, "path": t.path}


# ---------------------------------------------------------------- 文件选择框
PS_DIALOG = r"""
[Console]::OutputEncoding=[System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms | Out-Null
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.WindowState = 'Minimized'
$owner.Show()
if ('{mode}' -eq 'folder') {{
  $d = New-Object System.Windows.Forms.FolderBrowserDialog
  $d.Description = 'Select folder'
  $d.ShowNewFolderButton = $true
  if ($d.ShowDialog($owner) -eq 'OK') {{ [Console]::Out.Write($d.SelectedPath) }}
}} else {{
  $d = New-Object System.Windows.Forms.OpenFileDialog
  $d.Multiselect = $true
  $d.Filter = 'NetEase ({filter})|{patterns}|All files (*.*)|*.*'
  if ($d.ShowDialog($owner) -eq 'OK') {{ [Console]::Out.Write(($d.FileNames -join "`n")) }}
}}
$owner.Close()
"""


def pick_paths(mode: str, patterns: str = "*.ncm") -> list[str]:
    script = PS_DIALOG.format(mode=mode, patterns=patterns, filter=patterns)
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = out.stdout.decode("utf-8", "replace").strip()
        return [p for p in text.splitlines() if p.strip()]
    except Exception:
        return []


# ---------------------------------------------------------------- 业务动作
def do_scan(dirs: list[str], include_ncm: bool, job: Job) -> dict:
    job.reset("scan")
    job.log(f"开始扫描 {len(dirs)} 个目录")
    try:
        tracks = library.scan(
            dirs,
            progress=lambda d, t, n: job.progress(d, t, n),
        )
        if not include_ncm:
            tracks = [t for t in tracks if t.kind != "ncm"]
        tracks.sort(key=lambda t: (os.path.dirname(t.path).lower(), t.name.lower()))
        for i, t in enumerate(tracks):
            t.uid = f"f{i}"
        APP.reset_matches()
        APP.tracks = tracks
        APP.track_map = {t.uid: t for t in tracks}
        by_dir = {}
        for t in tracks:
            by_dir[t.dir] = by_dir.get(t.dir, 0) + 1
        stats = {
            "files": len(tracks),
            "by_dir": by_dir,
            "ncm": sum(1 for t in tracks if t.kind == "ncm"),
            "flac": sum(1 for t in tracks if t.ext == ".flac"),
            "mp3": sum(1 for t in tracks if t.ext == ".mp3"),
            "lrc": sum(1 for t in tracks if t.lrc),
            "dirs": len(set(t.dir for t in tracks)),
            "dups": sum(1 for t in tracks if t.dup > 1),
        }
        APP.scan_info = {"stats": stats, "dirs": dirs,
                         "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        job.log(f"扫描完成：{stats['files']} 个文件（ncm {stats['ncm']} / flac {stats['flac']} / mp3 {stats['mp3']}）")
        job.finish({"stats": stats})
        return {"stats": stats, "tracks": [track_brief(t) for t in tracks]}
    except Exception as e:  # noqa: BLE001
        job.log(f"扫描失败：{e}", "error")
        job.finish({"error": str(e)})
        raise


def do_match(job: Job) -> dict:
    job.reset("match")
    if not APP.playlist:
        job.finish({"error": "还没有歌单"})
        raise ValueError("还没有歌单")
    if not APP.tracks:
        job.finish({"error": "还没有扫描曲库"})
        raise ValueError("还没有扫描曲库")
    job.log(f"开始匹配：{APP.playlist['count']} 首 ↔ {len(APP.tracks)} 个文件")
    res = matcher.match(APP.playlist["tracks"], APP.tracks, APP.manual)
    APP.plan = None
    APP.extra_ids = res["extra"]
    APP.rows = res["rows"]
    APP.match_stats = res["stats"]
    st = res["stats"]
    job.log(f"匹配完成：命中 {st['matched']}，待确认 {st['weak']}，缺失 {st['missing']}，"
            f"重复 {st['dupe']}，本地多余 {st['extra']}")
    job.finish({"stats": st})
    return res


def do_decrypt(paths: list[str], outdir: str, threads: int, delete_src: bool,
               job: Job) -> dict:
    files = []
    for p in paths:
        if os.path.isdir(p):
            for cur, _dirs, names in os.walk(p):
                for n in names:
                    if n.lower().endswith(".ncm"):
                        files.append(os.path.join(cur, n))
        elif p.lower().endswith(".ncm"):
            files.append(p)
    files = sorted(set(files))
    job.reset("decrypt")
    if not files:
        job.log("没有找到 .ncm 文件", "warn")
        job.finish({"ok": 0, "fail": 0, "errors": []})
        return {"ok": 0, "fail": 0, "errors": []}

    job.log(f"共 {len(files)} 个 ncm，{threads} 线程并行解密"
            + (f"，输出到 {outdir}" if outdir else "，输出到源目录"))
    ok = fail = 0
    errors = []
    outputs = []
    counter = {"n": 0}
    clock = threading.Lock()

    def work(src):
        nonlocal ok, fail
        dst = None
        if outdir:
            ok_probe, meta = ncm.probe(src)
            base = (f"{meta.artist_text} - {meta.title}" if meta.title else
                    os.path.splitext(os.path.basename(src))[0])
            base = ncm.safe_name(base)
            ext = meta.fmt or "flac"
            dst = os.path.join(outdir, f"{base}.{ext}")
            n = 2
            while os.path.exists(dst):
                dst = os.path.join(outdir, f"{base} ({n}).{ext}")
                n += 1
        r = ncm.decrypt_file(src, dst)
        with clock:
            counter["n"] += 1
            if r["ok"]:
                ok += 1
                outputs.append({"path": r["dst"], "fmt": r["format"],
                                "size": r["bytes"], "title": (r["meta"].title if r["meta"] else "")})
                if delete_src:
                    try:
                        os.remove(src)
                    except OSError:
                        pass
            else:
                fail += 1
                errors.append(f"{os.path.basename(src)}: {r['error']}")
            job.progress(counter["n"], len(files), os.path.basename(r.get("dst") or src))
        return r

    with ThreadPoolExecutor(max_workers=max(1, min(threads, 16))) as ex:
        list(ex.map(work, files))

    job.log(f"解密结束：成功 {ok}，失败 {fail}", "ok" if fail == 0 else "warn")
    for e in errors[:20]:
        job.log(e, "error")
    result = {"ok": ok, "fail": fail, "errors": errors[:50], "outputs": outputs[:200]}
    job.finish(result)
    return result


def do_apply(keys: list[str], job: Job) -> dict:
    if not APP.plan:
        raise ValueError("还没有生成方案")
    items = APP.plan["items"]
    if keys:
        s = set(keys)
        items = [it for it in items if it["key"] in s]
    job.reset("apply")
    todo = [it for it in items if it["action"] in ("move", "rename", "copy")]
    job.log(f"开始执行：{len(todo)} 个动作")
    out = organizer.apply_plan(items, JOURNALS,
                               progress=lambda d, t, n: job.progress(d, t, n),
                               mode=APP.plan.get("mode", "move"))
    for e in out["errors"][:20]:
        job.log(e, "error")
    job.log(f"执行完成，成功 {out['count']} 个文件操作，日志 {os.path.basename(out['journal'])}",
            "ok" if not out["errors"] else "warn")
    job.finish(out)
    return out


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "TrackOrder/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.close_connection = True

    # --- 工具
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _static(self, path: str):
        rel = path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB, rel))
        if not full.startswith(WEB):
            self._send(403, b"forbidden", "text/plain")
            return
        if not os.path.isfile(full):
            self._send(404, b"not found", "text/plain")
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
        }.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype)

    # --- 路由
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            if p in ("/", "/index.html"):
                return self._static("index.html")
            if p.startswith("/static/"):
                return self._static(p[len("/static/"):])
            if p == "/api/ping":
                return self._json({"app": "trackorder", "version": VERSION})
            if p == "/api/bootstrap":
                return self._json(self.bootstrap())
            if p == "/api/job":
                since = int((q.get("since") or ["0"])[0])
                return self._json(APP.job.snapshot(since))
            if p == "/api/journals":
                return self._json({"ok": True, "items": self.journals()})
            if p == "/favicon.ico":
                return self._static("app.ico")
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path
        # 只收 application/json：浏览器里任何第三方页面都无法用表单跨站打进来
        # （简单请求带不了这个 Content-Type，带得动就要先过预检，而我们不回 CORS 头）
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._json({"ok": False, "error": "只接受 application/json"}, 415)
        try:
            body = self._body()
            if p == "/api/settings":
                incoming = dict(body.get("settings") or {})
                if "dirs" in incoming:
                    incoming["dirs"] = norm_dirs(incoming["dirs"])
                if any(k in incoming and incoming[k] != APP.settings.get(k)
                       for k in ("dirs", "include_ncm")):
                    APP.reset_matches()
                    APP.tracks, APP.track_map, APP.scan_info = [], {}, None
                if any(k in incoming and incoming[k] != APP.settings.get(k)
                       for k in ("template", "pad", "target_mode", "target_dir", "conflict", "rename_lrc")):
                    APP.plan = None
                APP.settings.update(incoming)
                save_settings(APP.settings)
                return self._json({"ok": True, "settings": APP.settings})
            if p == "/api/dir/check":
                raw = (body.get("path") or "").strip().strip('"\'')
                if not raw:
                    return self._json({"ok": False, "error": "路径为空"})
                path = os.path.abspath(os.path.expandvars(raw))
                exists = os.path.exists(path)
                is_dir = os.path.isdir(path)
                files = subdirs = 0
                if is_dir:
                    exts = library.AUDIO_EXTS | {".ncm"}
                    try:
                        with os.scandir(path) as it:
                            for ent in it:
                                try:
                                    if ent.is_dir():
                                        subdirs += 1
                                    elif os.path.splitext(ent.name)[1].lower() in exts:
                                        files += 1
                                except OSError:
                                    continue
                    except OSError as e:
                        return self._json({"ok": False, "error": f"目录无法读取：{e}"})
                return self._json({"ok": True, "path": path, "exists": exists,
                                   "is_dir": is_dir, "files": files, "subdirs": subdirs})
            if p == "/api/pick":
                paths = pick_paths(body.get("mode", "folder"), body.get("patterns", "*.ncm"))
                return self._json({"ok": True, "paths": paths})
            if p == "/api/playlist":
                return self._json(self.api_playlist(body))
            if p == "/api/playlist/manual":
                pl = playlist.parse_manual(body.get("text", ""))
                APP.playlist = pl
                APP.reset_matches()
                return self._json({"ok": True, "playlist": self.playlist_brief(pl)})
            if p == "/api/library/scan":
                dirs = norm_dirs(body.get("dirs") or [])
                include_ncm = body.get("include_ncm", True)
                res = do_scan(dirs, include_ncm, APP.job)
                APP.settings["include_ncm"] = include_ncm
                APP.settings["dirs"] = dirs
                save_settings(APP.settings)
                return self._json({"ok": True, **res})
            if p == "/api/match":
                if "manual" in body:
                    APP.manual = {int(k): v for k, v in (body["manual"] or {}).items()}
                res = do_match(APP.job)
                return self._json({"ok": True, "rows": self.rows_brief(),
                                   "stats": res["stats"],
                                   "extra": [track_brief(APP.track_map[u]) for u in res["extra"]
                                             if u in APP.track_map]})
            if p == "/api/name-preview":
                # Preview one filename without saving settings or generating a plan.
                from types import SimpleNamespace
                rows = [r for r in APP.rows if r.get("uid") in APP.track_map]
                if rows:
                    first = rows[0]
                    track = APP.track_map[first["uid"]]
                    idx, entry = first["i"], first["entry"]
                else:
                    track = SimpleNamespace(name="林夏 - 潮汐.flac", title="潮汐",
                                            artists=["林夏"], album="沿岸", ext=".flac")
                    idx, entry = 1, {}
                pad = int(body.get("pad") or 0)
                if pad not in (2, 3, 4):
                    pad = organizer.auto_pad(max((r["i"] for r in rows), default=1))
                tpl = body.get("template") or organizer.DEFAULT_TEMPLATE
                name = organizer.render(tpl, idx, pad, track, entry) + track.ext
                return self._json({"ok": True, "name": name, "sample": not rows})
            if p == "/api/plan":
                APP.settings.update({k: body[k] for k in
                                     ("template", "pad", "target_mode", "target_dir",
                                      "conflict", "rename_lrc") if k in body})
                save_settings(APP.settings)
                opts = dict(APP.settings)
                opts.update({k: body[k] for k in body if k in opts})
                opts["only"] = body.get("only")
                opts["library_root"] = (APP.settings.get("dirs") or [""])[0]
                APP.plan = organizer.build_plan(APP.rows, APP.track_map, opts)
                return self._json({"ok": True, "plan": APP.plan})
            if p == "/api/apply":
                if APP.job.running:
                    return self._json({"ok": False, "error": "还有任务在跑"}, 409)
                keys = body.get("keys") or []
                threading.Thread(target=self._bg, args=(do_apply, (keys, APP.job),),
                                 daemon=True).start()
                return self._json({"ok": True})
            if p == "/api/decrypt":
                if APP.job.running:
                    return self._json({"ok": False, "error": "还有任务在跑"}, 409)
                args = (body.get("paths") or [], body.get("outdir") or "",
                        int(body.get("threads") or 4),
                        bool(body.get("delete_src")), APP.job)
                threading.Thread(target=self._bg, args=(do_decrypt, args), daemon=True).start()
                return self._json({"ok": True})
            if p == "/api/undo":
                f = body.get("file") or ""
                path = os.path.join(JOURNALS, os.path.basename(f))
                if not os.path.isfile(path):
                    return self._json({"ok": False, "error": "日志文件不存在"})
                res = organizer.undo(path, progress=lambda d, t, n: APP.job.progress(d, t, n))
                return self._json({"ok": True, "result": res, "journals": self.journals()})
            if p == "/api/open":
                target = body.get("path") or ""
                if os.path.exists(target):
                    subprocess.Popen(["explorer", os.path.normpath(target)])
                    return self._json({"ok": True})
                return self._json({"ok": False, "error": "路径不存在"})
            if p == "/api/quit":
                self._json({"ok": True})
                threading.Timer(0.4, lambda: os._exit(0)).start()
                return
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
        except playlist.PlaylistError as e:
            self._json({"ok": False, "error": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)

    def _bg(self, fn, args):
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            APP.job.log(f"任务异常：{e}", "error")
            APP.job.finish({"error": str(e)})

    # --- 数据组装
    def api_playlist(self, body) -> dict:
        link = (body.get("link") or "").strip()
        cookie = APP.settings.get("cookie") if body.get("use_cookie") else ""
        proxy = APP.settings.get("proxy") or ""
        pl = playlist.fetch(link, cookie=cookie or "", proxy=proxy,
                            progress=lambda m: APP.job.log(m))
        APP.playlist = pl
        APP.reset_matches()
        return {"ok": True, "playlist": self.playlist_brief(pl)}

    @staticmethod
    def playlist_brief(pl: dict) -> dict:
        d = {k: v for k, v in pl.items() if k != "tracks"}
        d["tracks"] = pl["tracks"][:3000]
        return d

    def rows_brief(self) -> list:
        out = []
        for r in APP.rows:
            t = APP.track_map.get(r["uid"])
            out.append({
                "i": r["i"], "entry": r["entry"], "uid": r["uid"], "score": r["score"],
                "status": r["status"], "note": r.get("note", ""),
                "candidates": r.get("candidates", []),
                "file": track_brief(t) if t else None,
            })
        return out

    def journals(self) -> list:
        items = []
        if os.path.isdir(JOURNALS):
            for n in sorted(os.listdir(JOURNALS), reverse=True):
                if not n.endswith(".json"):
                    continue
                p = os.path.join(JOURNALS, n)
                try:
                    with open(p, encoding="utf-8") as f:
                        j = json.load(f)
                    items.append({
                        "file": n, "created": j.get("created", ""),
                        "count": len(j.get("records", [])),
                        "undone": bool(j.get("undone_at")),
                        "size": os.path.getsize(p),
                    })
                except Exception:
                    continue
        return items[:50]

    def bootstrap(self) -> dict:
        return {
            "ok": True,
            "version": VERSION,
            "settings": APP.settings,
            "presets": organizer.PRESETS,
            "playlist": self.playlist_brief(APP.playlist) if APP.playlist else None,
            "scan": APP.scan_info,
            "tracks": [track_brief(t) for t in APP.tracks],
            "manual": APP.manual,
            "extra": [track_brief(APP.track_map[u]) for u in APP.extra_ids if u in APP.track_map],
            "stats": APP.match_stats,
            "rows": self.rows_brief() if APP.rows else [],
            "plan": APP.plan,
            "journals": self.journals(),
            "paths": {"data": DATA, "journals": JOURNALS, "root": ROOT},
            "python": sys.version.split()[0],
        }


class NativeApi:
    """暴露给前端的原生能力（pywebview 注入为 window.pywebview.api）。

    选目录走系统原生对话框，前端直接拿到真实路径，
    不再依赖外部脚本去弹框。
    """

    def chrome(self, action):
        """Only expose the fixed set of standard window operations."""
        if sys.platform != "win32":
            return None
        import webview
        import ctypes
        from System import Action
        from System.Windows.Forms import FormWindowState, Screen
        window = webview.windows[0]
        form = window.native
        if action == "state":
            return form.WindowState == FormWindowState.Maximized
        if action == "close":
            window.destroy()
            return True
        edges = ("left", "right", "top", "tl", "tr", "bottom", "bl", "br")

        def dispatch():
            if action == "min":
                form.WindowState = FormWindowState.Minimized
            elif action == "toggle":
                if form.WindowState == FormWindowState.Maximized:
                    form.WindowState = FormWindowState.Normal
                else:
                    screen = Screen.FromControl(form)
                    bounds = screen.WorkingArea
                    bounds.Offset(-screen.Bounds.Left, -screen.Bounds.Top)
                    form.MaximizedBounds = bounds
                    form.WindowState = FormWindowState.Maximized
            elif action == "move" or action in edges:
                user = ctypes.windll.user32
                if not user.GetAsyncKeyState(1) & 0x8000:
                    return
                hwnd = ctypes.c_void_p(form.Handle.ToInt64())
                user.ReleaseCapture()
                cmd = 0xF012 if action == "move" else 0xF001 + edges.index(action)
                user.PostMessageW(hwnd, 0x0112, cmd, 0)
        form.Invoke(Action(dispatch))
        return form.WindowState == FormWindowState.Maximized

    def pick(self, mode: str = "folder") -> dict:
        try:
            import webview
            win = webview.windows[0] if webview.windows else None
            if win is None:
                return {"ok": False, "paths": [], "error": "窗口还没准备好"}
            if mode == "folder":
                res = win.create_file_dialog(webview.FOLDER_DIALOG)
            else:
                res = win.create_file_dialog(
                    webview.OPEN_DIALOG, allow_multiple=True,
                    file_types=("网易云加密音频 (*.ncm)", "所有文件 (*.*)"),
                )
            paths = [str(x) for x in (res or [])]
            return {"ok": True, "paths": paths}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "paths": [], "error": f"{type(e).__name__}: {e}"}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys as _s
        et = _s.exc_info()[0]
        if et and issubclass(et, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def find_browser() -> str:
    cands = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def open_window(url: str):
    exe = find_browser()
    if not exe:
        webbrowser.open(url)
        return
    # 窗口配置放 %LOCALAPPDATA%，别把几十兆浏览器缓存塞进工具目录
    base = os.environ.get("LOCALAPPDATA") or DATA
    profile = os.path.join(base, "TrackOrder", "window-profile")
    os.makedirs(profile, exist_ok=True)
    args = [exe, f"--app={url}", f"--user-data-dir={profile}",
            "--window-size=1400,940", "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate,MediaRouter", "--disable-sync"]
    try:
        subprocess.Popen(args, close_fds=True)
    except Exception:
        webbrowser.open(url)


def try_native(url: str) -> bool:
    """用 pywebview 开一个原生窗口，阻塞到窗口关闭。失败返回 False。"""
    try:
        import webview
    except Exception as e:  # noqa: BLE001
        print(f"pywebview 不可用（{e}），改用浏览器窗口")
        return False
    try:
        webview.create_window(
            "曲序 TrackOrder", url,
            width=1400, height=940, min_size=(1120, 700),
            background_color="#151619", text_select=True,
            frameless=sys.platform == "win32", easy_drag=False,
            js_api=NativeApi(),
        )
        import inspect
        options = {}
        if "icon" in inspect.signature(webview.start).parameters:
            options["icon"] = os.path.join(WEB, "app.ico")
        webview.start(**options)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"原生窗口启动失败（{e}），改用浏览器窗口")
        return False


def port_free(port: int) -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def running_instance(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            return b"trackorder" in r.read(200)
    except Exception:
        return False


def serve_in_thread(srv) -> threading.Thread:
    t = threading.Thread(target=srv.serve_forever, name="http", daemon=True)
    t.start()
    return t


def main():
    port = 5117
    argv = sys.argv[1:]
    if "--port" in argv:
        port = int(argv[argv.index("--port") + 1])
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(JOURNALS, exist_ok=True)
    want_window = "--no-window" not in argv
    force_browser = "--browser" in argv

    # 已经有实例在跑：直接把窗口指过去，不再起第二个服务
    if running_instance(port):
        url = f"http://127.0.0.1:{port}/"
        print(f"已有实例在 {port} 端口运行，直接打开窗口：{url}")
        if want_window:
            if force_browser or not try_native(url):
                open_window(url)
        return

    chosen = None
    for p in range(port, port + 12):
        if port_free(p):
            chosen = p
            break
    if not chosen:
        print("找不到空闲端口")
        return

    url = f"http://127.0.0.1:{chosen}/"
    srv = Server(("127.0.0.1", chosen), Handler)
    print(f"曲序 v{VERSION} 已启动：{url}")

    if not want_window:
        serve_in_thread(srv)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            srv.shutdown()
        return

    serve_in_thread(srv)

    # 首选：原生窗口（pywebview + WebView2）。
    # 窗口关掉 = 进程退出，不会留后台。
    if not force_browser and try_native(url):
        srv.shutdown()
        return

    # 兜底：系统浏览器 app 模式（没装 pywebview 或 WebView2 缺运行时）
    print("改用浏览器窗口")
    open_window(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
