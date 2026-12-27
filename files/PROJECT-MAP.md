# PROJECT-MAP.md — 这个项目里哪些文件能动、哪些碰不得

> **清理前必读。** 2026-12-09 那次清理删掉了 `build/` 和 `data/previews/`，
> 一个让出片停在第 4 步报 `FileNotFoundError`，一个让网页上的主题缩略图全变空框。
> 两个都长得像垃圾目录，实际都是运行时读写。
>
> **判断一个目录能不能删，不看名字，看 `grep`：**
> ```bash
> grep -rn "目录名" data/*.py
> ```
> 有引用就是运行时依赖，不能删。

---

## 一、绝对不能删（运行时读写，删了功能直接坏）

| 路径 | 谁在用 | 删了会怎样 |
|---|---|---|
| `build/` | `make_video.py:17` `OUTDIR` | 配音 mp3 和分段 mp4 写不进去，出片停在 4/4，报 `FileNotFoundError: build/q-xxx.mp3` |
| `data/previews/thumb/*.jpg` | `server.py` `/theme-thumb/` 接口 | 网页主题选择器全部空框 |
| `data/previews/shot/*.png` | `server.py` `/theme-shot/` 接口 | 点「预览」看大图时报 404 |
| `data/sfx/` | `make_video.py:18` `SFX` | 倒计时「嘟嘟」和揭晓「叮」全没了；`countdown2.mp3` 是两声版（2026-12-08 裁的） |
| `frames/` | `pipeline.py` 截图步骤输出 | 会重新生成，但**不要手动删**——出片中途删会中断 |
| `data/episode.json` | 每期题目，`make_frames` / `make_video` 都读 | 出片无题可出 |
| `data/bg.json` | 当前背景主题 | 背景退回默认墨黑 |
| `data/ai-config.json` | 模型和配音配置 | 接口调用失败 |

---

## 二、核心代码（改的时候小心，别删）

### 出片主链路
```
ui.html          网页界面（单文件）
server.py        HTTP 服务，/preview /generate /theme-thumb 等路由
pipeline.py      四步流水线，每步一个 worker 进程
pick.py          抽题：按难度配额、去重、避开出过的题
pick_worker.py   常驻出题进程（launch/worker_daemon 拉起）。服务里高频起 python
                 子进程会被拦（退出码 5），所以改成复用一个进程
make_frames.py   生成 video-frames.html（帧的 HTML + CSS）
shot_py.py       用系统 Chrome 的 CDP 截图（playwright 装不上，别换）
make_video.py    TTS 合成 + ffmpeg 拼段
themes.py        8 个主题的配色、变量、额外 CSS
motifs.py        主题装饰小图形
bg.py            背景配置与预设清单
opening.py       开头语（配音念整句，封面去「本期是」）
caption.py       发布文案
settings.py      路径设置（视频输出到 F:\抖音快问快答）
version.py       版本号与更新记录
ledger.py        期次档案（永久流水账）
```

### 题库处理
```
dedup.py         字面判重
point_dedup.py   考点判重（模型）
level.py         难度标注 A/B/C/D
tag_bank.py      标签体系
bank_fix.py      网页改动的持久化覆盖层（优先级最高）
make_topic.py    按主题生成题目
make_stems.py    只补题干
taste.py         口味档案
```

### AI 调用
```
ai_client.py     对话/TTS 配置与调用
ai_options.py    补干扰项 + 一句解析
ai_check.py      审题（keep/fix/drop）
ai_expl.py       补解析
ai_fill.py       补缺字段
```

### 工具
```
launch.py        启动器（点桌面图标跑的，会检测代码更新后重启）
gen_thumbs.py    重建主题缩略图（playwright 装不上，用 CDP 版）
_cleanup.py      清理脚本，带 --go 开关，默认 dry-run
ffutil.py        找 ffmpeg
net.py           联网工具
step_wrap.py     线程栈包装
worker_daemon.py worker 守护
grab.py          抖音抓题（Playwright + 系统 Edge）
```

### 历史批处理脚本（**不要删**）

`import_*.py`、`merge_*.py`、`parse_*.py`、`retry_*.py`、`audit_*.py`、
`ai_check_line.py`、`ai_check_poem.py`、`ai_cost.py`、`bench_models.py`、
`classics.py`、`clean.py`、`facts.py`、`gen_options.py`、`importer.py`、
`make_gallery.py`、`make_sfx.py`、`make_shortcut.py`、`make_voices.py`、
`poem_expl.py`、`render_themes.py`、`rescue.py`、`song_cn.py`、`song_wiki.py`、
`build.py`、`merge.py`、`pickdir.ps1`（选目录对话框）、`_dy_search.py`。

这些是当时各批入库用的，服务跑起来用不到，但**不代表能删**：

- 脚本之间互相 import。`fix_expl.py` 被核心的 `ai_fill.py` 依赖；
  `ai_opts_huizong.py` 被 `rescue.py`、`retry_huizong.py` 引用；
  `poem_gen.py`、`song_gen.py` 也各自被几个脚本引用。
- 全部加起来才几百 KB，删了省不出空间，风险却是断掉一条链。

**结论：代码（`*.py`）一律不动。清理只清数据文件。**
真要删某个脚本，先 `grep -rn "import 模块名\|from 模块名" data/*.py` 看有没有人依赖它。

---

## 三、题库数据（删了期就没了）

### 统一题库（`pick.load()` / `dedup.load_bank()` 会读，**新增文件必须同步三处**）
```
topic-unified.json      专题题（世界之最/中国之最/江河湖库/桥梁/宇宙）
facts-unified.json      事实题
k12-unified.json        K12
unified.json            主库（最大，2.1M）
mh-unified.json         百万英雄
huizong-unified.json    微信汇总文案
jiaguo-unified.json     家国小百科
song-unified.json       歌曲
poem-unified.json       诗词
classics-unified.json   古文
libai-unified.json      李白
rescue-unified.json     争议救回
douyin-unified.json     抖音抓题
```

### 旧格式题库（部分仍在用）
```
quiz-bank.json  k12-bank.json  mh-bank.json  judge-bank.json
huizong-bank.json  jiaguo-bank.json  song-bank.json
```

### 生成物（可重建，但重建要跑一轮，别随手删）
```
bank-tags.json       标签（tag_bank 生成）
bank-level.json      难度（level 生成）
bank-fix.json        网页改动覆盖层
expl-fix.json        解析修正
opts_cache.json      选项缓存
_topic_alias.json    主题别名缓存
_topic_scope.json    同域校验缓存
```

---

## 四、配置与状态

| 文件 | 用途 |
|---|---|
| `ai-config.json` | 模型、TTS 引擎和音色（现在是 edge + 晓晓） |
| `bg.json` | 当前背景主题 |
| `settings.json` | 视频输出路径等 |
| `episode.json` | 本期题目（会被 /generate 覆盖） |
| `status.json` | 出片进度与日志（正在跑时不要读改） |
| `episode-ledger.jsonl` | **永久流水账**，一期一行，期号从这里算 |
| `_out_seq.txt` | 期文件夹全局流水号上次用到的值（删除会回退重号） |
| `history.json` | 最近 30 期，**只管查重**，不是档案 |
| `changelog.jsonl` | 版本更新记录（网页底部读它） |
| `VERSION` | 当前版本号 |
| `ai-usage.jsonl` | 模型用量 |
| `pending-edits.json` | 网页上采纳/编辑产生的事件，还没归属到某一期的先存这里；出片时并入那期的 `edits`。**删了会丢用户的修改记录** |
| `taste-log.jsonl` | 口味档案的改动日志 |
| `taste-rules.json` | 口味档案的可自动校验规则 |

---

## 五、数据源（题库的原料，删了无法重新生成）

| 目录 | 内容 | 大小 |
|---|---|---|
| `data/xcz/` | 政治理论、常识判断题库（含图片和缺失清单） | 47M |
| `data/ext/` | 扩展数据集（cmmlu 等） | 25M |
| `data/jk/` | 题库源（q.json + LICENSE） | 6.7M |
| `data/bg/` | 自定义背景图上传目录（`bg.py` 会自动重建，空了不影响） | 空 |

另有两个界面文件在 `data/` 下：`ui.html`（主界面，单文件）、`themes.html`（主题预览页）。
`data/icon.ico` 是图标。

---

## 六、可以删（缓存、日志、中间产物、备份）

```bash
# 备份（改坏了才用得上，平时可删）
*.bak  *.bak-*  *.bak2-*  *.bak1202
unified.bak.json  judge-bank.bak.json  episode-ledger.jsonl.bak

# 日志
server.log  worker.log  _make_topic.log

# 运行时临时文件（服务重启会重建）
_worker_pid.txt  _worker_ready.txt  _task_done.txt
_task_result.json  _boot.json  _make_status.json
_last_error.txt  _preview_fail.txt

# 中间产物 / 样本
demo-pick.json  mh-demo.json  mh-sample.json  facts-sample.json
song-sample.json  huizong-raw.json  jiaguo-raw.json
huizong-opts.json  jiaguo-opts.json  huizong-audit.json  jiaguo-audit.json
fix-done-1/2/3.json  fix-batch.json  poem-check.json
poem-line-check.json  bank-drop.json  song-cn.json  grab-dropped.json
grab-disputed.json  rescue-opts.json  video-quiz.json

# 空目录
data/bg/（没有自定义背景图时就是空的，删了会自动重建）

# Python 缓存
data/__pycache__/
```

**清理用 `python data/_cleanup.py`（不带参数是预览），确认后加 `--go`。**
不要手写 `rm -rf`，不要用通配符扫目录。

---

## 七、顶层目录

```
C:\Users\Mike\WorkBuddy\2026-11-10-00-12-56\
├── build\                配音 mp3 + 分段 mp4（运行时，不能删）
├── data\                 全部代码、题库、配置
├── docs\
│   ├── DEV-SPEC.md       开发规格
│   └── IDEA-vps-monitor.md
├── frames\               截图输出（每次出片重写）
├── avatar-changshi.png   头像
├── video-frames.html     帧页面（每次出片重写）
├── requirements.txt      依赖清单
├── start.bat / setup.bat 换电脑部署用：启动 / 建桌面快捷方式
├── README-部署.md        部署说明（自带 runtime，解压双击）
└── make_deploy.py        生成 dist/ 部署包（含 runtime + 清理规则）
```

视频成品不在项目里：`F:\抖音快问快答\`。

---

## 八、三条教训

**1. 名字像垃圾的，可能是运行时目录。** `build` 和 `previews` 两次踩坑。
删前 `grep -rn "名字" data/*.py`，比看名字准。

**2. 新增题库文件要同步三处 load 清单**：`pick.load()`、`dedup.load_bank()`、
`tag_bank`。漏一处会导致补题时看不见老题，同一批知识点生两遍。

**3. 验收时照 `ls` 抄文件名，别凭记忆敲。** 我把 `facts-unified.json`
写成 `fact-unified.json`，报过一次「关键文件缺失」的假警报。
