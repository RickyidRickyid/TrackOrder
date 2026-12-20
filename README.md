<div align="center">
  <img src="web/brand.png" width="88" alt="曲序唱片图标">
  <h1>曲序 TrackOrder</h1>
  <p>让本地音乐按网易云歌单的顺序播放。匹配文件，预览新名字，再一键整理。</p>
  <p>
    <a href="https://github.com/RickyidRickyid/TrackOrder/releases/download/v1.0.3/TrackOrder-1.0.3-Windows.exe"><img src="docs/windows.svg" width="244" alt="下载独立版 EXE · 39.0 MB"></a>
    &nbsp;
    <a href="https://github.com/RickyidRickyid/TrackOrder/releases/download/v1.0.3/TrackOrder-1.0.3-Lite.zip"><img src="docs/lite.svg" width="244" alt="下载轻量版 ZIP · 9.6 MB"></a>
  </p>
  <p>Windows 10 / 11　·　<a href="https://github.com/RickyidRickyid/TrackOrder/releases/tag/v1.0.3">v1.0.3</a>　·　<a href="CHANGELOG.md">更新日志</a>　·　<a href="https://github.com/RickyidRickyid">Ricky</a></p>
</div>

![曲序 v1.0.3 整理预览：核对原文件名、歌单序号和新文件名](docs/preview.png)

## 选哪个版本？

| 下载 | 启动方式 |
| --- | --- |
| [**独立版 · EXE**](https://github.com/RickyidRickyid/TrackOrder/releases/download/v1.0.3/TrackOrder-1.0.3-Windows.exe) | **首次使用推荐。** 自带 Python，双击运行。 |
| [**轻量版 · ZIP**](https://github.com/RickyidRickyid/TrackOrder/releases/download/v1.0.3/TrackOrder-1.0.3-Lite.zip) | 适合已有 Python 3.10+ 的电脑。完整解压后双击「曲序-轻量版.exe」，别单独移动启动器。 |

两个版本功能相同。原生窗口使用 WebView2；轻量版还需安装 `pywebview` 才能使用原生窗口，否则会打开浏览器。

## 第一次整理

播放器按文件名排序时，歌单的第一首可能排到最后。曲序按歌单给文件名加上序号，例如 **林夏 - 潮汐.mp3** → **01. 林夏 - 潮汐.mp3**。还可以把 `VipSongsDownload` 中的歌曲归并到主目录。

1. **导入歌单**　粘贴分享链接、歌单 ID，或手动输入曲目表。
2. **扫描曲库**　选择音乐目录，子目录会一并扫描。
3. **核对匹配**　优先检查标黄的曲目。按 `Ctrl + F` 搜索，点「改绑」更换文件或忽略曲目。
4. **生成并执行**　先核对新文件名，再勾选要处理的歌曲。首次使用可选「复制副本」保留原件。

> [!TIP]
> 在设置页可查看整理记录并整批撤销。默认重名时自动加后缀；如果主动选择覆盖，撤销无法找回被替换的文件。

| 导入歌单 | 关于曲序 |
| :---: | :---: |
| [![歌单导入工作台](docs/import.png)](docs/import.png) | [![关于曲序与作者信息](docs/about.png)](docs/about.png) |

以上为 v1.0.3 Windows 原生窗口截图，整理预览使用示例曲库。点击图片查看原图。

曲序仅整理本地已有文件，不提供音乐下载。项目与网易云音乐无隶属关系，未获其授权或认可。仅限个人非商业使用，详见 [使用许可](LICENSE)。

<details>
<summary><strong>功能清单与性能记录</strong></summary>

## 功能特性

| 能力 | 说明 |
|---|---|
| 歌单顺序还原 | 走官方 `trackIds` 数组，包含重复曲目与已下架曲目占位，顺序与客户端一致 |
| 多形态输入 | 分享链接、短链、纯歌单 ID、手动粘贴列表，四种都行 |
| 智能匹配 | 标题 + 艺人双维度模糊匹配，自动跳过已下架、识别重复条目 |
| 三种落盘方式 | 原地改名 / 归并到主目录（修复 VIP 分裂）/ 复制副本（保留原件） |
| 冲突不覆盖 | 重名自动加 ` (2)`，默认永不覆盖已有文件 |
| 缺失保留序号 | 本地没找到的歌标红提示，但序号空位保留，其他歌的序号仍与歌单一致 |
| 歌词同步 | `.lrc` 跟着音频一起改名 / 搬运 |
| 可撤销 | 每次执行写 JSON 日志，一键回滚全部文件操作 |
| NCM 解密 | 本地离线解密网易云 `.ncm`，纯 Python 实现，不联网、不需要账号 |
| 零运行时依赖 | 源码方式只用 Python 标准库；提供单文件 exe，双击即用 |

**实测数据**（i7-14700HX / NVMe）：

- 828 个文件的曲库扫描 2.2 秒
- 1268 首的歌单拉取（含分页补全）3.2 秒
- 6 个 `.ncm` 并行解密 1.6 秒
- 端到端自检：98 个文件随机打乱 + 半数移入 VIP 目录，匹配 95 首、**错配 0**、撤销后全部还原


</details>

<details>
<summary><strong>源码启动与输入输出说明</strong></summary>

### 源码运行

```
双击 启动.bat
```

或者：

```
python app.py
```

可选参数：

```
python app.py --no-window      只起服务，不自动开窗口
python app.py --browser        强制用浏览器窗口（对比用）
python app.py --port 5200      指定端口（默认 5117，被占用时自动往后找）
```

### 输入说明

#### 歌单链接格式

以下写法都支持，粘贴到输入框即可：

```
https://music.163.com/playlist?id=24381616&userid=123456
https://music.163.com/#/playlist?id=24381616
https://y.music.163.com/m/playlist?id=24381616
https://163cn.tv/xxxxxxx        （客户端分享出来的短链）
24381616                        （纯歌单 ID）
```

也可以点「改为粘贴歌曲列表」，一行一首、自己排序：

```
周杰伦 - 晴天
陈奕迅 - 十年
只有歌名也可以
```

**私密歌单**需要 Cookie：登录 music.163.com → F12 打开开发者工具 → 任选一个请求 → 复制请求头里的整段 `Cookie` → 粘贴到「设置 → 网易云 Cookie」→ 导入时打开「使用 Cookie」开关。

#### 本地目录结构

按网易云默认的下载结构就行，不需要提前整理：

```
D:\数据\music\
├── 歌手A - 歌名1.flac          ← 普通歌曲
├── 歌手A - 歌名1.lrc
├── 歌手B,歌手C - 歌名2.mp3
└── VipSongsDownload\           ← VIP 下载（大小写不敏感）
    ├── 歌手D - 歌名3.ncm       ← 未解密
    └── 歌手E - 歌名4.flac      ← 已解密
```

扫描时按优先级读取三种信息：

1. 音频标签（FLAC 的 Vorbis Comment、MP3 的 ID3v2 / ID3v1）里的标题、艺人、专辑
2. `.ncm` 文件头里的元数据（只读文件头，不解密音频）
3. 文件名按第一个 ` - ` 切开，左边艺人、右边歌名

可以填多个目录，也支持整个盘。`.ncm` 默认参与匹配和改名，不想动它们就在扫描时关掉「包含未解密的 .ncm」。

### 输出说明

#### 命名模板

默认 `{idx}. {orig}`，只在原文件名前加序号，其他一个字不动。

| 变量 | 含义 | 示例 |
|---|---|---|
| `{idx}` | 歌单里的序号，按位宽补零 | `07` |
| `{orig}` | 原文件名（不含扩展名） | `周杰伦 - 晴天` |
| `{title}` | 匹配到的歌名 | `晴天` |
| `{artists}` | 艺人，多个用逗号连 | `周杰伦` |
| `{album}` | 专辑名 | `叶惠美` |

内置五种模板，也可以自己写。位宽默认自动：少于 100 首用 2 位，100–999 用 3 位，1000 以上用 4 位。

#### 文件去向

| 模式 | 行为 | 适用场景 |
|---|---|---|
| 原地改名 | 文件不动，只改名字 | 只想恢复顺序 |
| 归并到主目录 | 把 VIP 目录里的歌搬进主目录统一编号 | 想彻底修复分类分裂（默认） |
| 复制副本 | 原文件不动，另存一份排序后的 | 想先看效果或保留原始备份 |

#### 日志与撤销

每次执行在 `data/journals/` 生成一份 JSON，记录每个文件的「从哪到哪」。界面上的「撤销上次整理」或设置页的日志列表都能回滚。撤销只回滚改名和移动，**不删除任何文件**；如果原位置已被占用，会跳过并报告，不会覆盖。

### 命令行解密

也可以不进界面，直接解密单个文件：

```
python -m core.ncm "D:\数据\music\VipSongsDownload\xxx.ncm"
```

输出到源文件旁边，命名 `艺人 - 歌名.flac` / `.mp3`，真实格式从音频头判断，不信元数据里的 `format` 字段。

---

</details>

<details>
<summary><strong>项目目录</strong></summary>

## 目录结构

```
netease-order-fixer/
├── app.py                  本地服务 + 路由 + 任务调度 + 拉起窗口
├── core/
│   ├── aes.py              AES-128 ECB（FIPS-197 实现，自测向量通过）
│   ├── ncm.py              NCM 解密 + 文件名净化 + 防覆盖
│   ├── tags.py             FLAC / ID3 标签读取
│   ├── library.py          目录扫描、标签回退、同名 .lrc 配对、重复检测
│   ├── playlist.py         链接解析、接口拉取、粘贴模式
│   ├── matcher.py          归一化 + 相似度 + 贪心分配
│   └── organizer.py        方案生成、冲突处理、执行、撤销
├── web/
│   ├── index.html          单页骨架 + 内联图标精灵
│   ├── app.css             设计令牌与全部样式
│   └── app.js              全部前端交互（原生 JS，无框架）
├── tools/
│   ├── make_icon.py        生成 assets/app.ico（纯标准库，无 Pillow）
│   ├── build_icons.py      生成界面图标精灵（Lucide，缓存到 tools/icons/）
│   └── icons/              Lucide SVG 缓存，保证离线可重建
├── assets/app.ico          程序图标
├── tools/release.py        发布：打 tag、导出源码归档、建 release、上传附件
├── tests/selftest.py       端到端自检（在临时目录跑，不碰真实曲库）
├── data/                   设置、日志（运行时生成，已 gitignore）
├── RELEASING.md            发布流程与回退约定
├── 启动.bat                源码方式启动
├── 打包.bat                重新打包 exe
└── 发布.bat                发布新版本
```

**技术栈**：Python 3 + 原生 HTML/CSS/JavaScript，无前端框架、无构建步骤、无 npm。

运行期只有一个第三方依赖：**pywebview**（提供原生窗口和系统对话框）。它底层调系统的 WebView2，不打包浏览器内核，所以 exe 只有 14 MB，而 Electron 同类产物通常 80 MB 起。

---

</details>

## 注意事项

### 冲突与缺失怎么处理

| 情况 | 处理方式 |
|---|---|
| 目标文件名已存在 | 默认加 ` (2)`、` (3)`，不覆盖；可选「跳过」或「覆盖」 |
| 同一首歌有多个版本（`.ncm` + 已解密 `.flac`） | 优先用解密后的无损文件，`.ncm` 原地不动 |
| 歌单里有、本地找不到 | 标红「缺失」，不参与改名，但保留序号空位 |
| 歌单里同一首歌出现两次 | 第二条标「重复条目」并跳过——本地只有一份文件，变不成两份 |
| 本地有、歌单里没有 | 列在「多余文件」里，完全不动 |
| 匹配分数 62%–86% | 标黄「待确认」，可手动改绑或解除绑定 |
| 匹配分数低于 62% | 直接算缺失，不会瞎配 |
| 已下架的曲目 | 保留序号占位，界面标注 |
| 文件名含 `<>:"/\|?*` 等非法字符 | 替换成 `_` 或全角字符；结尾的点和空格去掉；`CON`、`PRN` 等保留名加下划线前缀 |
| 名字超过 120 字符 | 截断并保留扩展名 |

### 约束

- **只改名字和位置，从不删除文件**。「解密后删除源 .ncm」是唯一会删文件的操作，默认关闭。
- **不下载音乐**，只处理已经在你硬盘上的文件。
- **解密完全本地**，不联网、不上传、不需要账号。
- **只支持 `.ncm`**，酷狗的 `.kgm/.kgma` 未实现（算法不同且未验证）。
- **只跑 Windows**。窗口用 pywebview + WebView2 承载，需要系统有 WebView2 运行时（Win11 自带，Win10 装过 Edge 的也有）；缺了会退回浏览器窗口模式。
- **跨盘移动是复制**：同盘改名是 `os.replace`，瞬间完成；跨盘会实际复制再删源文件，大文件会慢。
- **长路径**：超过 260 字符的路径在部分系统上会失败，会记录到错误里，不中断其他文件。
- **序号跟歌单走**：歌单顺序变了重新生成方案即可；模板里的 `{orig}` 会带上上一次的序号，介意就改用 `{title}`。

### 已知限制

- 匹配靠标题和艺人，本地文件被改过名且没有标签时可能对不上，需要手动改绑。
- 歌单里同名不同版本（原版 / Live / Remix）如果本地都有，可能配错，界面会标黄提示。
- 单用户单进程，同时开两个窗口会各自起服务（端口自动 +1），状态不共享。
- 单文件 exe 首次启动要解包，冷启动比源码方式慢 1–2 秒；杀软可能对 PyInstaller 产物误报，加白名单即可。
- 仓库不含 `曲序.exe`（构建产物不入库），需要时用 `打包.bat` 自行生成。

### 安全提示

`data/settings.json` 里可能保存你粘贴的网易云 Cookie，`data/journals/` 里有本机绝对路径。`data/` 已被 `.gitignore` 排除，**不要手动把这两个目录提交到任何仓库**。

---

<details>
<summary><strong>技术细节、自检与打包</strong></summary>

## 技术细节

### NCM 解密

`core/ncm.py`，纯 Python + 标准库。算法与密钥来自对本地工具 `网易云解密工具.exe` 的静态分析（Qt 静态链接的 x64 原生 PE，无壳）：

```
.rdata 0x0C43448   AudioDecryptClass / DecryptFactory / DecryptThread / sigDecrypt
.rdata 0x0C44788   "CTENFDAM"                          容器魔数
.rdata 0x0C44798   23 31 34 6c 6a 6b 5f 21 5c 5d 26 30 55 3c 27 28  → 元数据 AES-128 密钥
                   68 7a 48 52 41 6d 73 6f 35 6b 49 6e 62 61 78 57  → 密钥盒 AES-128 密钥
.rdata 0x0C44810   musicName / format / artist / album / flac / APIC
```

容器结构：

```
"CTENFDAM" | 2B | u32 key_len | key_blob(xor 0x64) | u32 meta_len | meta_blob(xor 0x63)
| u32 crc | 5B | u32 cover_len | cover | 音频流（256 字节周期密钥流异或）
```

解密流程：`key_blob ^ 0x64` → AES-128-ECB 解出核心密钥 → 剥掉 `neteasecloudmusic` 前缀 → RC4-KSA 变体生成 256 字节密钥流 → 音频流按 256 字节周期异或。元数据是 `meta_blob ^ 0x63` → 去 `163 key(Don't modify):` → Base64 → AES-128-ECB → 去 `music:` → JSON。

验证方式：解出的 MP3 有完整 ID3 头且帧同步密度符合码率，FLAC 是合法 `fLaC` + STREAMINFO，元数据的歌名/艺人/专辑与文件名一致。

### 窗口与文件对话框

界面是本地 HTML，跑在 pywebview 开的原生窗口里（WinForms 宿主 + WebView2 控件）。后端仍是同一个 `http.server`，只绑 `127.0.0.1`，窗口加载的就是这个本地地址。

选目录 / 选文件不走网页的 `<input type=file>`（浏览器出于安全不给真实路径），而是通过 pywebview 的 JS 桥调用系统对话框：

```js
// web/app.js
const r = await window.pywebview.api.pick('folder');
```

```python
# app.py: NativeApi.pick()
res = win.create_file_dialog(webview.FOLDER_DIALOG)
```

拿到的是完整的 `D://...` 路径，直接进扫描流程。浏览器兜底模式下才回落到服务端接口。

后端只接受 `Content-Type: application/json` 的 POST（返回 415 拒绝其他类型），这样浏览器里任何第三方页面都无法用表单跨站打到这些接口上。

### 界面与图标

图标统一用 **Lucide**（v0.488.0，ISC 协议，24×24 网格，圆头描边）。不引 CDN、不装前端依赖，全部内联成 SVG symbol：

```
python tools/build_icons.py     # 拉取/更新图标，重写 index.html 的 ICONS 区
```

尺寸七档 `ico-xs` 12 / `sm` 14 / `md` 16 / `lg` 18 / `xl` 22 / `2xl` 26 / `3xl` 34，描边宽度随尺寸反向补偿；颜色走 `currentColor`；圆角、阴影收进 `--r-*`、`--sh-*` 令牌。

### 自检

```
python tests/selftest.py "D:\数据\music"
```

会把若干首歌复制到临时目录、打乱顺序、跑完整流程、校验序号是否与歌单一致、再撤销并确认全部还原。全程不碰真实曲库。

### 重新打包

```
python -m pip install pyinstaller
打包.bat
```

### 发布

每次发布都必须带源码归档，并且对应一个 git tag。流程和回退方式见 [RELEASING.md](RELEASING.md)：

```
python tools/release.py 1.1.0
```

或手动：

```
python tools/make_icon.py
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "曲序" --icon "assets/app.ico" --add-data "web;web" app.py
```

---

</details>

## 版权与免责声明

版权所有 (c) 2026 **Ricky / RickyidRickyid**。All Rights Reserved.

- 本项目的源代码、文档、图标等全部内容著作权归作者所有。
- 允许个人学习、研究、整理自有音乐文件等**非商业**用途，修改和分发时须保留版权声明。
- **未经作者书面许可，不得用于任何商业用途**，包括销售、捆绑、付费分发、集成进商业产品或服务。
- 本软件按「现状」提供，不附带任何担保。作者不对使用本软件造成的文件丢失、损坏、账号异常、法律纠纷等任何直接或间接损失负责。
- 本软件仅对本机已有文件做重命名、移动、解密等本地操作，不提供、不分发任何音乐内容；使用者应自行确保对所处理文件的合法权利，并遵守所在地区法律法规及相关平台服务条款。

> **使用后果自负，请勿用于商业用途。**

完整条款见 [LICENSE](LICENSE)。

## 第三方组件

| 组件 | 协议 | 用途 |
|---|---|---|
| [Lucide](https://lucide.dev) | ISC | 界面图标 |
| [PyInstaller](https://pyinstaller.org) | GPL + exception | 仅构建期打包使用 |
