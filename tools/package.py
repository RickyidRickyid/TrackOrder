"""把 dist 里的产物整理成可发布的形态。

    python tools/package.py

做两件事：
  1. 独立版 exe 原样保留（自带运行时，单文件）
  2. 轻量版打成 zip：启动器 exe + 源码 + 依赖清单

轻量版必须带源码——它自己不包含解释器，靠旁边的 app.py 干活。
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
LITE_EXE = "曲序-轻量版.exe"
STANDALONE_EXE = "曲序-独立版.exe"
LITE_ZIP = "曲序-轻量版.zip"
BUNDLE = "曲序-轻量版"

# 轻量版要带上的源码与文档
FILES = ["app.py", "requirements.txt", "README.md", "CHANGELOG.md", "LICENSE", "启动.bat"]
DIRS = ["core", "web"]


def version() -> str:
    with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
        m = re.search(r'VERSION\s*=\s*"([\d.]+)"', f.read())
    return m.group(1) if m else "0.0.0"


def main() -> int:
    exe = os.path.join(DIST, LITE_EXE)
    if not os.path.isfile(exe):
        print(f"缺少 {LITE_EXE}，先跑 打包.bat 或 PyInstaller")
        return 1

    stage = os.path.join(DIST, "_lite")
    if os.path.isdir(stage):
        shutil.rmtree(stage)
    os.makedirs(stage)

    shutil.copy2(exe, os.path.join(stage, LITE_EXE))
    for name in FILES:
        src = os.path.join(ROOT, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(stage, name))
    for name in DIRS:
        src = os.path.join(ROOT, name)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(stage, name),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    out = os.path.join(DIST, LITE_ZIP)
    if os.path.exists(out):
        os.remove(out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for cur, _dirs, names in os.walk(stage):
            for n in names:
                full = os.path.join(cur, n)
                rel = os.path.relpath(full, stage)
                z.write(full, os.path.join(BUNDLE, rel))
    shutil.rmtree(stage, ignore_errors=True)

    v = version()
    print(f"版本 {v}")
    for name in (STANDALONE_EXE, LITE_EXE, LITE_ZIP):
        p = os.path.join(DIST, name)
        if os.path.isfile(p):
            print(f"  {name:<22} {os.path.getsize(p)/1048576:5.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
