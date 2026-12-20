"""发布一个版本：打 tag → 生成源码归档 → 建 GitHub Release → 上传附件。

用法：
    python tools/release.py 1.1.0             正常发布
    python tools/release.py 1.1.0 --dry-run   只做检查，不写任何东西
    python tools/release.py --list            列出历史 release

设计上刻意强制三件事：
  1. 工作区必须干净（未提交的改动不允许进入发布快照）
  2. 先 push 分支，再打 tag，最后从 tag 导出源码归档
  3. 归档内容要做完整性校验，缺文件直接中止

凭据来源（按顺序）：环境变量 GH_TOKEN / GITHUB_TOKEN → git credential（已登录的凭据管理器）
代理来源：git config http.proxy → 环境变量 HTTPS_PROXY
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
API = "https://api.github.com"

# 附件名必须是 ASCII（GitHub 会把非 ASCII 名替换成 default.<ext>）
ASSET_ALIASES = {
    "曲序.exe": "TrackOrder-{version}-win64.exe",
    "曲序-独立版.exe": "TrackOrder-{version}-standalone-win64.exe",
    "曲序-轻量版.exe": "TrackOrder-{version}-lite-launcher-win64.exe",
    "曲序-轻量版.zip": "TrackOrder-{version}-lite-win64.zip",
}

# 轻量版的裸启动器不发——它单独存在没有意义，发的是打好源码的 zip
SKIP_ASSETS = {"曲序-轻量版.exe"}

REQUIRED = ["app.py", "README.md", "LICENSE", "RELEASING.md",
            "core/ncm.py", "web/index.html", "web/app.js", "tools/release.py"]


# ---------------------------------------------------------------- git / 环境
def run(cmd: list[str], check: bool = True, input_text: str | None = None) -> str:
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       input=input_text, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise SystemExit(f"命令失败：{' '.join(cmd)}\n{p.stdout}{p.stderr}")
    return (p.stdout or "").strip()


def git(*args: str, check: bool = True) -> str:
    return run(["git", *args], check=check)


def ensure_clean():
    dirty = git("status", "--porcelain")
    if dirty:
        print("工作区不干净，先提交再发布：\n")
        print(dirty)
        print("\n提交后再跑一次：git add -A && git commit -m \"...\"")
        raise SystemExit(2)


def ensure_pushed(branch: str):
    git("push", "-u", "origin", branch)


def tag_exists(tag: str) -> bool:
    return bool(git("tag", "--list", tag))


def remote_repo() -> tuple[str, str]:
    url = git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", url)
    if not m:
        raise SystemExit(f"看不懂 origin：{url}")
    return m.group(1), m.group(2)


def proxy() -> str:
    p = git("config", "--get", "http.proxy", check=False)
    if p:
        return p
    return os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""


def token() -> str:
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        v = os.environ.get(key)
        if v:
            return v.strip()
    try:
        out = run(["git", "credential", "fill"], input_text="protocol=https\nhost=github.com\n\n")
    except SystemExit:
        out = ""
    for line in out.splitlines():
        if line.startswith("password="):
            return line[len("password="):].strip()
    raise SystemExit("拿不到 GitHub 凭据：设 GH_TOKEN，或先用 git 登录一次")


# ---------------------------------------------------------------- HTTP
def call(method: str, url: str, tok: str, body: dict | None = None,
         raw: bytes | None = None, content_type: str = "application/json",
         allow_404: bool = False) -> dict:
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"token {tok}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "trackorder-release")
    if data is not None:
        req.add_header("Content-Type", content_type)
    handlers = [urllib.request.ProxyHandler({"https": proxy(), "http": proxy()})] if proxy() else \
               [urllib.request.ProxyHandler({})]
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=300) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if allow_404 and e.code == 404:
            return {}
        detail = e.read().decode("utf-8", "replace")[:400]
        raise SystemExit(f"GitHub API {method} {url} -> {e.code}\n{detail}")


# ---------------------------------------------------------------- 归档
def make_archive(tag: str, version: str) -> str:
    os.makedirs(DIST, exist_ok=True)
    name = f"netease-order-fixer-{version}-source.zip"
    path = os.path.join(DIST, name)
    if os.path.exists(path):
        os.remove(path)
    # git archive 直接导出 tag 指向的树，不带工作区未提交内容
    run(["git", "archive", "--format=zip",
         f"--prefix=netease-order-fixer-{version}/",
         "-o", path, tag])
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    flat = [n.split("/", 1)[1] for n in names if "/" in n]
    missing = [r for r in REQUIRED if r not in flat]
    if missing:
        raise SystemExit(f"源码归档不完整，缺少：{missing}")
    print(f"源码归档：{name}（{len(flat)} 个文件，{os.path.getsize(path)/1024:.0f} KB）")
    return path


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def notes_for(tag: str, version: str) -> str:
    prev = git("describe", "--tags", "--abbrev=0", f"{tag}^", check=False)
    rng = f"{prev}..{tag}" if prev else tag
    log = git("log", "--pretty=format:- %s", rng, check=False)
    files = git("diff", "--name-only", rng, check=False) if prev else ""
    return f"""## 曲序 TrackOrder v{version}

{log or '- 首个版本'}

### 安装

- 独立版：双击 `TrackOrder-{version}-standalone-win64.exe`，不需要装任何东西
- 轻量版：解压 `TrackOrder-{version}-lite-win64.zip`，`pip install pywebview` 后双击启动器
- 源码：`netease-order-fixer-{version}-source.zip` 解压后 `python app.py`

### 附件说明

| 文件 | 内容 |
|---|---|
| `netease-order-fixer-{version}-source.zip` | 完整源码归档，由 `git archive {tag}` 生成 |
| `TrackOrder-{version}-standalone-win64.exe` | 独立版，自带运行时 |
| `TrackOrder-{version}-lite-win64.zip` | 轻量版，启动器 + 源码 |

GitHub 页面上的 Source code (zip/tar.gz) 是平台自动生成的，与上面的源码归档内容一致。

### 校验

见下方 SHA256。发布对应提交：`{git('rev-parse', '--short', tag + '^{commit}')}`

### 声明

版权所有 (c) 2026 Ricky / RickyidRickyid。仅供个人非商业用途，**使用后果自负，请勿用于商业用途**。
详见 LICENSE。
"""


# ---------------------------------------------------------------- 主流程
def do_release(version: str, dry: bool = False):
    version = version.lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("版本号要写成 x.y.z，例如 1.1.0")
    tag = f"v{version}"

    ensure_clean()
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    owner, repo = remote_repo()
    print(f"仓库 {owner}/{repo}，分支 {branch}，目标 {tag}")

    if dry:
        print("dry-run：检查通过，未做任何写入")
        return

    ensure_pushed(branch)

    if tag_exists(tag):
        print(f"标签 {tag} 已存在，复用（不改指向）")
    else:
        git("tag", "-a", tag, "-m", f"曲序 TrackOrder v{version}")
        git("push", "origin", tag)
        print(f"已创建并推送标签 {tag}")

    archive = make_archive(tag, version)
    assets = [(archive, os.path.basename(archive))]

    # dist 里打好的 exe / zip 一起发（独立版、轻量版压缩包等）
    if os.path.isdir(DIST):
        for name in sorted(os.listdir(DIST)):
            path = os.path.join(DIST, name)
            if not os.path.isfile(path) or path == archive:
                continue
            if not name.lower().endswith((".exe", ".zip")) or name in SKIP_ASSETS:
                continue
            alias = ASSET_ALIASES.get(name, name)
            if not alias.isascii():
                alias = "asset" + os.path.splitext(name)[1]
            assets.append((path, alias.format(version=version)))

    tok = token()
    existing = call("GET", f"{API}/repos/{owner}/{repo}/releases/tags/{tag}", tok, allow_404=True)
    if existing.get("id"):
        rel = existing
        print(f"release 已存在（id {rel['id']}），只补传缺失的附件")
    else:
        body = notes_for(tag, version)
        rel = call("POST", f"{API}/repos/{owner}/{repo}/releases", tok, body={
            "tag_name": tag, "name": f"v{version}", "body": body,
            "draft": False, "prerelease": False,
        })
        print(f"已创建 release：{rel['html_url']}")

    have = {a["name"] for a in rel.get("assets", [])}
    for path, name in assets:
        if name in have:
            print(f"附件已存在，跳过：{name}")
            continue
        with open(path, "rb") as f:
            raw = f.read()
        ctype = "application/zip" if name.endswith(".zip") else "application/octet-stream"
        up = call("POST",
                  f"https://uploads.github.com/repos/{owner}/{repo}/releases/{rel['id']}/assets"
                  f"?name={urllib.parse.quote(name)}",
                  tok, raw=raw, content_type=ctype)
        print(f"已上传 {name}（{len(raw)/1048576:.1f} MB）→ {up.get('browser_download_url','')}")

    print("\nSHA256")
    for path, name in assets:
        print(f"  {sha256(path)}  {name}")
    print(f"\n完成：https://github.com/{owner}/{repo}/releases/tag/{tag}")


def do_list():
    owner, repo = remote_repo()
    tok = token()
    rels = call("GET", f"{API}/repos/{owner}/{repo}/releases?per_page=30", tok)
    if not rels:
        print("还没有 release")
        return
    for r in rels:
        assets = r.get("assets") or []
        names = ", ".join(a["name"] for a in assets) or "（无附件）"
        flag = "OK " if any(a["name"].endswith("-source.zip") for a in assets) else "缺源码"
        print(f"[{flag}] {r['tag_name']:<10} {r.get('published_at','')[:10]}  {names}")


def main():
    args = [a for a in sys.argv[1:]]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    if args[0] in ("--list", "-l"):
        do_list()
        return
    version = args[0]
    do_release(version, dry="--dry-run" in args)


if __name__ == "__main__":
    main()
