"""轻量版启动器：不打包运行时，直接调用本机已装的 Python 跑源码。

和独立版的区别只有一点——Python 从哪来：
    独立版：PyInstaller 把解释器、pywebview、pythonnet 全塞进 exe，双击就能跑
    轻量版：这个 exe 只负责找到本机 Python，然后把 app.py 交给它

查找顺序：QUXU_PYTHON 环境变量 → PATH 里的 pythonw/python → py -3 → 常见安装目录
优先选装了 pywebview 的解释器（能开原生窗口）；没有就退回任意 3.10+（浏览器窗口）。
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys

MIN_VER = (3, 10)
PROBE = ("import sys,importlib.util as u;"
         "print('%d.%d' % sys.version_info[:2]);"
         "print(1 if u.find_spec('webview') else 0)")
CREATE_NO_WINDOW = 0x08000000


def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def message(text: str, title: str = "曲序 TrackOrder", icon: int = 0x40) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, icon)
    except Exception:
        print(text)


def candidates() -> list[list[str]]:
    out: list[list[str]] = []
    seen: set[tuple] = set()

    def push(cmd: list[str]):
        key = tuple(cmd)
        if key not in seen:
            seen.add(key)
            out.append(cmd)

    env = os.environ.get("QUXU_PYTHON")
    if env and os.path.isfile(env):
        push([env])
    for name in ("pythonw.exe", "python.exe"):
        p = shutil.which(name)
        if p:
            push([p])
    for name in ("py.exe", "py"):
        p = shutil.which(name)
        if p:
            push([p, "-3"])
            push([p])
    roots = [os.environ.get("LOCALAPPDATA", ""), os.environ.get("PROGRAMFILES", ""),
             os.environ.get("PROGRAMFILES(X86)", "")]
    for root in roots:
        if not root:
            continue
        for ver in ("314", "313", "312", "311", "310"):
            for exe in ("pythonw.exe", "python.exe"):
                p = os.path.join(root, "Programs", "Python", f"Python{ver[:1]}{ver[1:]}", exe)
                if os.path.isfile(p):
                    push([p])
    return out


def probe(cmd: list[str]) -> tuple[tuple[int, int], bool] | None:
    try:
        r = subprocess.run(cmd + ["-c", PROBE], capture_output=True, text=True,
                           timeout=25, creationflags=CREATE_NO_WINDOW)
    except Exception:
        return None
    lines = [x.strip() for x in (r.stdout or "").strip().splitlines() if x.strip()]
    if len(lines) < 2 or "." not in lines[0]:
        return None
    try:
        ver = tuple(int(x) for x in lines[0].split("."))[:2]
    except ValueError:
        return None
    return ver, lines[1] == "1"


def main() -> int:
    here = base_dir()
    app_py = os.path.join(here, "app.py")
    if not os.path.isfile(app_py):
        message("轻量版需要和源码放在一起。\n\n"
                f"没找到：{app_py}\n\n"
                "请把 app.py、core、web 三个东西和这个 exe 放在同一个文件夹里；"
                "或者改用独立版（自带运行时，单独一个 exe 就能跑）。", icon=0x30)
        return 1

    best = None          # 有 pywebview 的
    fallback = None      # 能跑但没 pywebview 的
    for cmd in candidates():
        info = probe(cmd)
        if not info:
            continue
        ver, has_webview = info
        if ver < MIN_VER:
            continue
        if has_webview and best is None:
            best = cmd
            break
        if fallback is None:
            fallback = cmd

    chosen = best or fallback
    if not chosen:
        message("没找到可用的 Python。\n\n"
                "轻量版需要本机装有 Python 3.10 以上：\n"
                "  1. 从 python.org 安装（勾选 Add python.exe to PATH）\n"
                "  2. 执行 pip install pywebview\n\n"
                "或者改用独立版，它自带运行时，不需要这些。", icon=0x30)
        return 2

    subprocess.Popen(chosen + [app_py], cwd=here,
                     creationflags=CREATE_NO_WINDOW, close_fds=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
