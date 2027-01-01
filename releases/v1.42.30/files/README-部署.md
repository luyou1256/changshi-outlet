# 常识补给站 · 出片台 — 部署与更新说明

解压即用，**自带 Python 运行时和全部依赖**（`runtime/` 文件夹），目标电脑不需要装 Python。

## 下载（新电脑第一次安装）

- 全量包下载页：<https://github.com/luyou1256/changshi-outlet/releases/latest>
- 找最新版的附件 `changshi-outlet-full-vX.Y.Z.zip`（约 90–100MB）。
- 更新仓库：<https://github.com/luyou1256/changshi-outlet>（只放程序更新文件与版本清单，不放密钥、不放视频）

GitHub 打不开时，在链接前加镜像前缀，例如：

- `https://gh-proxy.org/https://github.com/luyou1256/changshi-outlet/releases/latest`
- `https://gh-proxy.com/https://github.com/luyou1256/changshi-outlet/releases/latest`

## 环境要求

- Windows 10 / 11 64 位
- 系统里有 **Edge 或 Chrome**（Win10/11 自带 Edge，用来渲染题卡截图和封面）
- 能联网（配音走 Edge 在线 TTS；AI 写文案/补题走 DeepSeek、通义千问 API）

## 部署步骤

1. 把压缩包解压到一个你有写权限的目录，例如 `D:\出片台`。
   - **不要放进 `C:\Program Files`**（写入会被系统拦）。
   - `runtime`、`data`、`start.bat`、`setup.bat` 必须在同一层，不要单独挪动某个文件夹。
2. 双击 **`setup.bat`** 一次 → 桌面出现「常识补给站-出片台」快捷方式。
3. 双击桌面快捷方式（或直接双击 `start.bat`）→ 浏览器自动打开 `http://127.0.0.1:8848`。
4. 第一次用先在网页「设置」里：
   - 选一下**输出目录**（视频和封面的保存位置），不选就输出到项目根目录；
   - 填上 AI 接口的 **API Key**（全量包里的 key 已清空，需要自己填）。

## 自动更新（新电脑装好一次之后）

- 网页顶栏有 **「检查更新」** 按钮；页面打开时也会自动查一次（没新版不打扰、断网不弹窗）。
- 发现新版时顶栏出现橙色 **「发现 vX.Y.Z · 立即更新」**，点一下 → 下载改动文件 → 校验 → 覆盖 → 必要时自动重启服务 → 页面刷新，全程不用手动解压。
- 更新采用**增量**方式：只下载版本清单里 sha256 变了的那几个文件（通常几 MB），不必重下 90MB 全量包；全量包只在**新电脑第一次安装**时用。
- 更新**不会动**每台电脑自己的东西：`settings.json`（输出目录）、`ai-config.json`（API Key）、`history.json`、`episode-ledger.jsonl`、`_out_seq.txt`、`episode.json`、`bank-fix.json` 等状态文件；被覆盖的旧文件会备份在 `data/_update_backup/`。
- 正在出片时点更新会被拒绝，等出片完成再点。
- 下载线路顺序：GitHub 直连 → gh-proxy.org → gh-proxy.com → jsDelivr；本机不通 GitHub 时自动走镜像。

## 本机开发目录说明（只对开发机）

开发机的 `runtime/`、`dist/`、`build/`、`frames/` 是目录联接，实际存放在
`D://workbuddy//changshi-chupiantai//` 下对应类别目录（runtime / build\dist /
cache\build / tmp\frames），用来给工作区瘦身。部署包解压出来的目录是普通目录，
不受影响；同步工具请把工作区的这四个联接目录排除，避免把 D 盘内容再扫进去。

## 包里装了什么

- `data/`：全部代码、题库（含 1 万多道题的 bank/unified 文件）、配置、期次档案、历史、背景主题缩略图、音效、数据源（`xcz`/`ext`/`jk`）。
- `runtime/`：随包 Python 3.13.12 + `edge-tts`、`imageio-ffmpeg`（含 ffmpeg）、`pillow`、`opencc`。
- `start.bat` / `setup.bat`：启动与创建桌面快捷方式。
- `PROJECT-MAP.md`：项目文件地图（哪些能动、哪些不能动）。
- `.workbuddy/memory/`、`docs/`：开发记录和文档。

**未包含**（都能自动重建，不用拷）：`build/` 缓存内容（留空目录）、`frames/`、`__pycache__`、日志、旧 `.bak` 备份、本机运行状态。

## 全量包已按新机器做的调整

- `data/ai-config.json` 的 **API Key 全部清空**（包是从公开仓库下载的，不带任何密钥）。模型地址、默认配音等保留；第一次用去网页「设置」填 Key。
- `data/settings.json` 的**输出目录已清空**，避免新电脑没有旧盘符导致出片失败；请在网页设置里重新选择。
- `data/status.json` 重置为 `idle`，`episode.json` 置空，打开页面不会带着别人电脑上的上一次样题。
- `data/_out_seq.txt` 保留打包时的流水号（本包为 `9`），所以新电脑上生成的第一个文件夹从下一个号开始，跟已发的目录接上；想从 `01` 重新开始，把该文件内容改成 `0`。
- 期次档案 `episode-ledger.jsonl` 和历史 `history.json` 都带着，各主题的「第几期」和排重会接着算，不会把发过的题再出一遍。
- 默认端口 `8848`。端口被占用时，在命令行执行 `set PORT=8850` 后再运行 `start.bat`。

## 不上传、自己拷走的东西

视频成品和封面图片在输出目录里，**不在这个包里**，也不在 GitHub 上。
要保留旧视频和封面，自己把输出目录整个拷到新电脑。

## 出问题时看哪里

- `data/server.log`、`data/worker.log`：服务和出题进程日志。
- 出片失败时网页「视频」页会显示卡在流水线的哪一步（选题 / 排版画面 / 截图 / 配音合成 / 封面）。
- 截图依赖 Edge/Chrome，找不到会报「找不到 Chrome 或 Edge」。
- 如果 `setup.bat` 提示 PowerShell 被禁用，也可以不建快捷方式，直接双击 `start.bat` 用。
- 更新后想回退：从 `data/_update_backup/` 把旧文件拷回原位；或重新下载上一个版本的全量包。
