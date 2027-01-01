# -*- coding: utf-8 -*-
"""项目清理：删掉历史遗留的备份、日志、测试产物。

**删之前先看 PROJECT-MAP.md（项目根目录）** —— 里面分了「绝对不能删 / 核心代码 /
题库 / 数据源 / 可以删」五档。2026-12-09 删错 build 和 previews 的教训就在那份文件里。


安全原则：
1. 只删下面显式列出的模式，不用「删所有 .json 里的旧文件」这种模糊规则。
2. 代码（*.py 除 _import_*/_p6）、题库（*-unified.json / *-bank.json）、
   配置（bg/ai-config/settings/bank-tags/bank-level/bank-fix）、
   流水账（episode-ledger/history/changelog/episode/status）、
   数据源（xcz/ext/jk/sfx）、文档（docs）一律不碰。
3. 先 dry-run 打印清单，确认后再真删。
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')

# 按文件名模式删（只在 data 目录内）
DATA_FILE_PATTERNS = [
    '*.bak', '*.bak-*', '*.bak2-*', '*.bak1202',
    '_import_*.py', '_p6.py', '_del_dup_nanjing.py',
    '*.log',
    'preview-*.png', '_all.png', '_motif_sheet.html',
    'cmp2_*.wav', 'tts-preview.wav',
    '_cosmos30.json', '_cosmos_keep.json', '_bridge20.json',
    '_river50.json', '_cn100.json', '_ws100.json',
    '_cn_keep.json', '_cn_final.json',
    '_dy_videos.json', '_dy_videos2.json',
    '_avoid.json', '_topic_candidates.json',
    'shot.js', 'shot_py_wrap.py',
]

# 整目录删
DATA_DIRS = [
    '__pycache__', '_frames', '_dy_search', '_voice_preview',
    '_shot_worker', '_dy_cache', '_dy_missing',
    'style-previews',
    # previews 不能删：/theme-thumb 和 /theme-shot 两个接口都从这里取图，
    # 删了网页上主题缩略图全变空框（2026-12-09 踩过）。
    # build 也不能删：make_video 的 OUTDIR，配音 mp3 和分段视频都写这里。
    '_backup_20261204_201827',
    '_chrome_dy',
    'motifs', 'bg',          # 空目录
]

# build 不在删除列表里：那是 make_video 的 OUTDIR（配音 mp3 + 分段 mp4），
# 删了出片会在第 4 步报 FileNotFoundError（2026-12-09 踩过）。
ROOT_DIRS = ['frames', '_recover', '音色试听', 'generated-images',
             'shots', 'shots2', 'shots3', 'shots4']

ROOT_FILES = ['.shot.js', '.shot2.js', '.shot3.js', '.shot4.js', '.shotf.js',
              'quiz-card-v2.html', 'quiz-cards-v3.html', 'quiz-sample.html',
              'judge-cards.html', 'quiz-sample.mp4', 'episode-01.mp4']

KEEP_NOTE = [
    'data 下所有核心 .py、ui.html、*-unified.json、*-bank.json',
    'bg.json / ai-config.json / settings.json / bank-tags.json / bank-level.json / bank-fix.json',
    'episode-ledger.jsonl / history.json / changelog.jsonl / episode.json / status.json',
    'xcz / ext / jk / sfx（数据源）、docs（文档）、themes.html',
    'build（配音与分段输出）、previews（主题缩略图与大图预览）',
    'avatar-changshi.png（头像）、requirements.txt、icon.ico',
]


def collect():
    files, dirs = [], []
    for pat in DATA_FILE_PATTERNS:
        for n in os.listdir(DATA):
            p = os.path.join(DATA, n)
            if os.path.isfile(p) and fnmatch.fnmatch(n, pat):
                files.append(p)
    for d in DATA_DIRS:
        p = os.path.join(DATA, d)
        if os.path.exists(p):
            dirs.append(p)
    for d in ROOT_DIRS:
        p = os.path.join(ROOT, d)
        if os.path.exists(p):
            dirs.append(p)
    for f in ROOT_FILES:
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            files.append(p)
    return files, dirs


def size_of(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    total = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return total


def main():
    dry = '--go' not in sys.argv
    files, dirs = collect()
    tot = sum(size_of(p) for p in files + dirs)
    print('%s：文件 %d 个，目录 %d 个，合计 %.0f MB\n'
          % ('DRY-RUN 清单' if dry else '开始删除', len(files), len(dirs), tot / 1048576))
    for p in sorted(dirs):
        print('  [目录] %-46s %6.1f MB' % (os.path.relpath(p, ROOT), size_of(p) / 1048576))
    for p in sorted(files):
        print('  [文件] %-46s %6.0f KB' % (os.path.relpath(p, ROOT),
                                          size_of(p) / 1024))
    print('\n保留不动：')
    for x in KEEP_NOTE:
        print('  -', x)
    if dry:
        print('\n这是预览。确认无误后加 --go 执行。')
        return
    ok = err = 0
    for p in dirs:
        try:
            shutil.rmtree(p)
            ok += 1
        except Exception as e:
            print('  删不掉', p, e)
            err += 1
    for p in files:
        try:
            os.remove(p)
            ok += 1
        except Exception as e:
            print('  删不掉', p, e)
            err += 1
    print('\n完成：删掉 %d 项，失败 %d 项，释放 %.0f MB'
          % (ok, err, tot / 1048576))


if __name__ == '__main__':
    main()
