"""排序方案生成与执行（重命名 / 归并 / 撤销）。

原则：
  * 只移动和改名，永不删除；
  * 目标已存在时默认不覆盖，加 " (2)" 后缀；
  * 每个动作都写进日志，可一键撤销。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time

ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
            *(f"lpt{i}" for i in range(1, 10))}

DEFAULT_TEMPLATE = "{idx}. {orig}"

PRESETS = [
    {"id": "prefix", "label": "保留原名，只加序号", "tpl": "{idx}. {orig}"},
    {"id": "full", "label": "序号 + 艺人 - 歌名", "tpl": "{idx}. {artists} - {title}"},
    {"id": "title", "label": "序号 + 歌名", "tpl": "{idx}. {title}"},
    {"id": "under", "label": "序号_歌名", "tpl": "{idx}_{title}"},
    {"id": "dash", "label": "序号 - 歌名", "tpl": "{idx} - {title}"},
]


def auto_pad(max_idx: int) -> int:
    if max_idx >= 1000:
        return 4
    if max_idx >= 100:
        return 3
    return 2


def safe_stem(s: str, limit: int = 120) -> str:
    s = ILLEGAL.sub("_", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    if len(s) > limit:
        s = s[:limit].rstrip(" .")
    if s.split(".")[0].lower() in RESERVED:
        s = "_" + s
    return s or "untitled"


def render(tpl: str, idx: int, pad: int, track, entry) -> str:
    num = str(idx).zfill(pad)
    orig = os.path.splitext(track.name)[0]
    artists = ", ".join(track.artists) or (", ".join(entry.get("artists") or []))
    title = track.title or entry.get("title") or orig
    text = (tpl.replace("{idx}", num)
               .replace("{orig}", orig)
               .replace("{title}", title)
               .replace("{artists}", artists)
               .replace("{album}", track.album or ""))
    text = re.sub(r"\s*-\s*(?=\.|$)", "", text)     # 艺人缺失时留下的空 "- "
    return safe_stem(text)


def _resolve_conflict(dst: str, taken: set[str], mode: str) -> tuple[str, str]:
    """返回 (最终路径, 备注)。"""
    key = os.path.normcase(os.path.abspath(dst))
    if key in taken or os.path.exists(dst):
        if mode == "overwrite":
            return dst, "将覆盖同名文件"
        if mode == "skip":
            return dst, "已存在，跳过"
        base, ext = os.path.splitext(dst)
        n = 2
        while True:
            cand = f"{base} ({n}){ext}"
            if os.path.normcase(os.path.abspath(cand)) not in taken and not os.path.exists(cand):
                return cand, f"重名，改用 ( {n} )"
            n += 1
            if n > 999:
                return dst, "重名过多"
    return dst, ""


def build_plan(rows, tracks_by_uid, opts: dict) -> dict:
    tpl = opts.get("template") or DEFAULT_TEMPLATE
    mode = opts.get("target_mode", "inplace")       # inplace | gather | copy
    target_dir = (opts.get("target_dir") or "").strip()
    conflict = opts.get("conflict", "suffix")
    rename_lrc = bool(opts.get("rename_lrc", True))
    only = opts.get("only")

    picked = [r for r in rows if r.get("uid")]
    if only is not None:
        s = set(int(x) for x in only)
        picked = [r for r in picked if r["i"] in s]
    max_idx = max([r["i"] for r in picked], default=1)
    pad = int(opts.get("pad") or 0) or auto_pad(max_idx)

    items = []
    taken: set[str] = set()
    for r in picked:
        t = tracks_by_uid.get(r["uid"])
        if not t:
            continue
        stem = render(tpl, r["i"], pad, t, r["entry"])
        ext = t.ext
        if mode == "gather":
            dst_dir = target_dir or opts.get("library_root") or t.dir
        else:
            dst_dir = t.dir
        dst = os.path.join(dst_dir, stem + ext)

        note = ""
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(t.path)):
            items.append({
                "key": f"{r['i']}", "i": r["i"], "uid": t.uid, "src": t.path,
                "src_name": t.name, "dst": dst, "dst_name": os.path.basename(dst),
                "dst_dir": dst_dir, "action": "same", "status": "same",
                "note": "已在目标位置", "lrc_src": t.lrc,
                "lrc_dst": "", "size": t.size,
            })
            taken.add(os.path.normcase(os.path.abspath(dst)))
            continue

        dst, note = _resolve_conflict(dst, taken, conflict)
        if note == "已存在，跳过":
            action, status = "skip", "skip"
        elif mode == "copy":
            action, status = "copy", "ok"
        else:
            action = "move" if t.dir and os.path.normcase(dst_dir) != os.path.normcase(t.dir) else "rename"
            status = "ok"

        lrc_dst = ""
        if rename_lrc and t.lrc:
            lrc_dst = os.path.join(dst_dir, os.path.splitext(os.path.basename(dst))[0] + ".lrc")
            if os.path.exists(lrc_dst) and os.path.normcase(lrc_dst) != os.path.normcase(t.lrc):
                lrc_dst = os.path.join(dst_dir,
                                       os.path.splitext(os.path.basename(dst))[0] + ".lrc")

        taken.add(os.path.normcase(os.path.abspath(dst)))
        items.append({
            "key": f"{r['i']}", "i": r["i"], "uid": t.uid, "src": t.path,
            "src_name": t.name, "dst": dst, "dst_name": os.path.basename(dst),
            "dst_dir": dst_dir, "action": action, "status": status,
            "note": note, "lrc_src": t.lrc, "lrc_dst": lrc_dst, "size": t.size,
        })

    planned = [it for it in items if it["action"] not in ("same", "skip")]
    warn = {
        "conflicts": sum(1 for it in items if it["note"].startswith("重名")),
        "overwrite": sum(1 for it in items if it["note"] == "将覆盖同名文件"),
        "skip": sum(1 for it in items if it["action"] == "skip"),
        "same": sum(1 for it in items if it["action"] == "same"),
        "planned": len(planned),
        "pad": pad,
    }
    return {"items": items, "warn": warn, "template": tpl, "mode": mode}


def _move(src: str, dst: str):
    if os.path.normcase(src) == os.path.normcase(dst):
        return
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    try:
        os.replace(src, dst)      # 同盘：原子改名
    except OSError:
        shutil.move(src, dst)     # 跨盘：复制后删除


def apply_plan(items, journal_dir: str, progress=None, mode: str = "move") -> dict:
    todo = [it for it in items if it["action"] in ("move", "rename", "copy")]
    total = len(todo) or 1
    done = 0
    errors = []
    records = []
    for it in todo:
        try:
            if it["action"] == "copy":
                os.makedirs(it["dst_dir"], exist_ok=True)
                shutil.copy2(it["src"], it["dst"])
                rec = {"op": "copy", "src": it["src"], "dst": it["dst"]}
            else:
                _move(it["src"], it["dst"])
                rec = {"op": "move", "src": it["src"], "dst": it["dst"]}
            records.append(rec)
            if it.get("lrc_src") and it.get("lrc_dst") and os.path.exists(it["lrc_src"]):
                try:
                    if it["action"] == "copy":
                        shutil.copy2(it["lrc_src"], it["lrc_dst"])
                    else:
                        _move(it["lrc_src"], it["lrc_dst"])
                    records.append({"op": "move", "src": it["lrc_src"], "dst": it["lrc_dst"]})
                except OSError as e:
                    errors.append(f"{os.path.basename(it['lrc_src'])} 歌词处理失败：{e}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{it['src_name']}：{e}")
        done += 1
        if progress:
            progress(done, total, it["dst_name"])

    stamp = time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(journal_dir, exist_ok=True)
    path = os.path.join(journal_dir, f"journal-{stamp}.json")
    journal = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode,
               "records": records}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(journal, f, ensure_ascii=False, indent=1)
    return {"journal": path, "count": len(records), "errors": errors}


def undo(path: str, progress=None) -> dict:
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    recs = [r for r in j.get("records", []) if r.get("op") == "move"]
    errors = []
    done = 0
    total = len(recs) or 1
    for r in reversed(recs):
        try:
            if os.path.exists(r["dst"]):
                if os.path.exists(r["src"]):
                    errors.append(f"{os.path.basename(r['src'])} 已存在，未覆盖")
                else:
                    _move(r["dst"], r["src"])
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))
        done += 1
        if progress:
            progress(done, total, os.path.basename(r.get("dst", "")))
    j["undone_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False, indent=1)
    return {"count": done, "errors": errors}
