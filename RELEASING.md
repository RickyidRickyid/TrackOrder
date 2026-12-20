# 发布流程

这个项目的每次发布都必须满足三条硬性要求，缺一条就算发布失败：

1. **改动先提交**：任何代码修改在动手前，工作区必须是干净的（`git status` 无输出）。
   没提交的改动不许叠加新改动，否则回退点就丢了。
2. **发布前打标签**：release 必须对应一个 annotated tag（`vX.Y.Z`），标签指向的提交就是
   这次发布的精确快照。没有标签就没有"对应的 git 快照"。
3. **必须带源码归档**：release 附件里必须有完整的源码 zip，且由 `git archive` 从该 tag
   生成——不是手动打包工作区。GitHub 自带的 Source code (zip/tar.gz) 算补充，不作为唯一来源。

## 一条命令完成

```
python tools/release.py 1.1.0
```

脚本会依次做：

```
检查工作区是否干净          → 不干净直接退出，不动任何东西
推送当前分支到 origin       → 保证远端有这次提交
创建 annotated tag vX.Y.Z  → 若已存在则复用，不改指向
git archive 生成源码 zip    → prefixed 目录，来自 tag 指向的提交
校验归档内容                → 必须含 app.py / core/ / web/ / README.md
创建 GitHub Release        → 标题、正文（自动汇总提交记录）、非草稿
上传源码 zip + exe（若存在）→ 打印资产直链与 SHA256
```

发布完再检查一遍：

```
python tools/release.py --list
```

列出所有 release、tag、附件和大小，确认每个都带着源码归档。

## 手动兜底

脚本跑不动（比如换机器没配凭据）时，按顺序手动来：

```
git status                      # 必须干净
git push origin main
git tag -a v1.1.0 -m "v1.1.0"
git push origin v1.1.0
git archive --format=zip --prefix=netease-order-fixer-1.1.0/ -o release-source.zip v1.1.0
```

然后在网页上 New release，选 `v1.1.0`，把 `release-source.zip` 拖进附件。

## 回退

```
git log --oneline --decorate     # 找到要回到的 tag
git checkout v1.0.0              # 只看
git reset --hard v1.0.0          # 真回退（会丢未推送的提交，先确认）
```

已发布的 tag 不要移动或删除——那等于篡改历史，别人 clone 下来会对不上。

## 版本号约定

`主版本.次版本.修订号`：

- 主版本：改了匹配算法、改了解密实现、文件命名规则不兼容
- 次版本：新增功能（比如支持新格式、新增模板变量）
- 修订号：修 bug、改文案、调样式

## 发布检查清单

- [ ] `git status` 干净，改动都已提交
- [ ] `python tests/selftest.py` 通过
- [ ] README 的功能描述与实际一致
- [ ] 版本号在三处一致：tag、README 顶部、`app.py` 的 `VERSION`
- [ ] release 附件里有源码 zip
- [ ] release 正文写清楚这版改了什么、有没有破坏性变更
