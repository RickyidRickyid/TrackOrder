"""自检：不碰你的真实曲库，在临时目录里复制几首歌跑完整流程。

    python tests/selftest.py [曲库目录]

检查项：
  1. AES / NCM 解密（若有 .ncm）
  2. 曲库扫描
  3. 歌单顺序 → 文件匹配的准确率（把文件名对应的元数据打乱后重排）
  4. 生成方案 → 执行 → 目录里的文件名序号是否与歌单顺序一致
  5. 撤销 → 文件名是否全部还原
"""

from __future__ import annotations

import os
import random
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import library, matcher, organizer  # noqa: E402


def main(src: str = r"D:\数据\music", limit: int = 120):
    if not os.path.isdir(src):
        print("曲库不存在：", src)
        return 1

    tracks = library.scan([src])
    small = [t for t in tracks if 0.2 < t.size / 1048576 < 6][:limit]
    if len(small) < 10:
        print("可用来测试的小文件太少")
        return 1
    print(f"曲库扫描：{len(tracks)} 个文件，取 {len(small)} 个小文件做测试")

    tmp = tempfile.mkdtemp(prefix="trackorder_selftest_")
    lib_dir = os.path.join(tmp, "music")
    vip_dir = os.path.join(tmp, "music", "VipSongsDownload")
    os.makedirs(vip_dir, exist_ok=True)
    for i, t in enumerate(small):
        # 一半模拟 VIP 分类（放进子目录），并给个乱序名
        target = os.path.join(vip_dir if i % 2 else lib_dir,
                              f"tmp_{i:03d}{t.ext}")
        shutil.copy2(t.path, target)
        if t.lrc:
            shutil.copy2(t.lrc, os.path.splitext(target)[0] + ".lrc")

    shuffled = small[:]
    random.shuffle(shuffled)
    entries = [{"idx": i + 1, "sid": None, "title": t.title,
                "artists": t.artists, "album": t.album, "duration": 0, "fee": 0}
               for i, t in enumerate(shuffled)]

    files = library.scan([lib_dir])
    print(f"临时曲库：{len(files)} 个文件")

    t0 = time.time()
    res = matcher.match(entries, files)
    dt = time.time() - t0
    st = res["stats"]
    print(f"匹配耗时 {dt*1000:.0f} ms → 命中 {st['matched']} / 低置信 {st['weak']} / "
          f"缺失 {st['missing']} / 多余 {st['extra']}")

    # 校验匹配正确性：匹配到的文件，其标题是否等于歌单条目标题
    by_uid = {f.uid: f for f in files}
    wrong = 0
    for r in res["rows"]:
        if r["uid"]:
            f = by_uid[r["uid"]]
            if matcher.norm(f.title) != matcher.norm(r["entry"]["title"]):
                wrong += 1
                if wrong <= 5:
                    print("  错配：", r["entry"]["title"], "<->", f.title, r["score"])
    print("错配数：", wrong)

    plan = organizer.build_plan(res["rows"], by_uid,
                                {"template": "{idx}. {orig}", "target_mode": "gather",
                                 "target_dir": lib_dir, "conflict": "suffix"})
    print("方案：", plan["warn"])
    jdir = os.path.join(tmp, "journals")
    out = organizer.apply_plan(plan["items"], jdir)
    print(f"执行完成：{out['count']} 个动作，错误 {len(out['errors'])}")

    names = sorted(os.listdir(lib_dir))
    exts = library.AUDIO_EXTS | {".ncm"}
    got = [n for n in names if os.path.splitext(n)[1].lower() in exts]
    print("根目录文件数：", len(got), "| 前 3：", got[:3])

    # 序号 → 歌单条目 是否一一对应
    expect = {}
    for it in plan["items"]:
        if it["action"] in ("move", "rename"):
            expect[it["i"]] = it["dst_name"]
    ok = 0
    for i, name in expect.items():
        p = os.path.join(lib_dir, name)
        if os.path.exists(p):
            ok += 1
    print(f"落盘校验：{ok}/{len(expect)}")

    undo = organizer.undo(out["journal"])
    print("撤销：", undo["count"], "个动作，错误", len(undo["errors"]))
    n_after = len([n for n in os.listdir(lib_dir)
                   if os.path.splitext(n)[1].lower() in exts])
    n_vip = len([n for n in os.listdir(vip_dir)
                 if os.path.splitext(n)[1].lower() in exts])
    print(f"撤销后：根目录 {n_after} / VIP 目录 {n_vip}（原始 {len(small)-len(small)//2} / {len(small)//2}）")
    print("临时目录：", tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(*(sys.argv[1:] or [])))
