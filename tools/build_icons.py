"""生成界面图标精灵（Lucide，ISC 协议）。

做三件事：
  1. 按语义 ID → Lucide 图标名的映射，从 jsdelivr 拉 SVG，缓存到 tools/icons/
  2. 去掉 width/height/class 等属性，只留 viewBox 内的路径，包成 <symbol>
  3. 替换 web/index.html 里 <!-- ICONS:BEGIN --> 到 <!-- ICONS:END --> 之间的内容

缓存存在时不再联网，所以离线也能重新生成。

    python tools/build_icons.py          # 缺什么拉什么
    python tools/build_icons.py --all    # 强制重拉
"""

from __future__ import annotations

import os
import re
import sys
import urllib.request

VERSION = "0.488.0"
BASE = f"https://cdn.jsdelivr.net/npm/lucide-static@{VERSION}/icons"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tools", "icons")
INDEX = os.path.join(ROOT, "web", "index.html")

# 语义 ID → Lucide 文件名。ID 沿用原有命名，避免改动 JS 里的引用。
ICONS = {
    "i-playlist": "list-music",
    "i-folder": "folder",
    "i-wand": "wand-sparkles",
    "i-lock": "lock",
    "i-refresh": "refresh-cw",
    "i-check": "check",
    "i-info": "info",
    "i-x": "x",
    "i-plus": "plus",
    "i-undo": "undo-2",
    "i-open": "external-link",
    "i-search": "search",
    "i-arrow-right": "arrow-right",
    "i-chevron-left": "chevron-left",
    "i-chevron-right": "chevron-right",
    "i-music": "music-4",
    "i-circle-check": "circle-check",
    "i-circle-x": "circle-x",
    "i-circle-alert": "circle-alert",
}

# 品牌图形由 make_icon.py 独立生成。
CUSTOM = {}


def fetch(name: str, force: bool = False) -> str:
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name + ".svg")
    if os.path.isfile(path) and not force:
        return open(path, encoding="utf-8").read()
    url = f"{BASE}/{name}.svg"
    req = urllib.request.Request(url, headers={"User-Agent": "trackorder-icon-build"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=20) as r:
        svg = r.read().decode("utf-8")
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    return svg


def inner(svg: str) -> str:
    body = svg[svg.index(">", svg.index("<svg")) + 1: svg.rindex("</svg>")]
    body = re.sub(r"\s+", " ", body).strip()
    return body


def main():
    force = "--all" in sys.argv
    parts = [
        f'<svg class="sprite" aria-hidden="true" focusable="false" '
        f'xmlns="http://www.w3.org/2000/svg">',
        f"  <!-- Lucide v{VERSION} · ISC License · https://lucide.dev -->",
    ]
    for sid, name in ICONS.items():
        try:
            svg = fetch(name, force)
        except Exception as e:  # noqa: BLE001
            print(f"[fail] {sid} <- {name}: {e}")
            raise
        parts.append(f'  <symbol id="{sid}" viewBox="0 0 24 24">{inner(svg)}</symbol>')
    for sid, body in CUSTOM.items():
        parts.append(f'  <symbol id="{sid}" viewBox="0 0 24 24">{body}</symbol>')
    parts.append("</svg>")
    sprite = "\n".join(parts)

    html = open(INDEX, encoding="utf-8").read()
    begin, end = "<!-- ICONS:BEGIN -->", "<!-- ICONS:END -->"
    if begin not in html or end not in html:
        print("index.html 里找不到 ICONS 标记")
        return 1
    new = re.sub(re.escape(begin) + r".*?" + re.escape(end),
                 begin + "\n" + sprite + "\n" + end, html, flags=re.S)
    open(INDEX, "w", encoding="utf-8").write(new)
    print(f"已写入 {len(ICONS) + len(CUSTOM)} 个 symbol（Lucide {VERSION}），"
          f"{len(sprite.encode('utf-8'))} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
