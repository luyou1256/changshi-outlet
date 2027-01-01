# -*- coding: utf-8 -*-
"""重建主题缩略图（previews/thumb/*.jpg）和大图预览（previews/shot/*.png）。

这两个目录 2026-12-09 清理时被我误删，它们没有生成脚本（render_themes.py 走
playwright，本机装不上）。这里改成复用 shot_py 的 CDP 截图：渲染一张包含
全部主题 .q 的页面，截 1080×1920，再缩成 270×480 的缩略图。

输出命名跟接口对齐：
- /theme-thumb/{key}.jpg  → previews/thumb/{key}.jpg
- /theme-shot/{key}.png   → previews/shot/{key}.png
"""
from __future__ import annotations

import io
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import make_frames as mf
import themes

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
THUMB = os.path.join(HERE, 'previews', 'thumb')
SHOT = os.path.join(HERE, 'previews', 'shot')
TMP_HTML = os.path.join(ROOT, '_thumb_src.html')
TMP_FRAMES = os.path.join(ROOT, '_thumb_frames')

SAMPLE = {
    't': 'choice', 'no': '02', 'topic': '人物',
    'stem': '史书中对嬴政的称呼主要是什么？',
    'opts': ['秦孝公', '秦王政', '秦庄襄王', '秦穆公'],
    'ans': 'B',
    'expl': '嬴政为嬴姓，名政，史书多称其为秦王政或始皇帝。',
}


def build_page():
    keys = list(themes.ORDER)
    parts = []
    for k in keys:
        th = themes.get(k)
        # 冒烟：套用主题的 CSS 变量和额外样式，只画背景 + 一帧答案
        mf.CUR_THEME = k
        body = mf.frame(SAMPLE, True, 20, land=False)
        css = (mf.CSS.replace('__VARS__', themes.var_block(k))
                       .replace('__BG__', th['bg'])
                       .replace('__EXTRA__', th['extra']))
        parts.append('<style>%s</style>%s' % (css, body))
    # 每个 .q 自带一套 <style>，同名选择器后者覆盖前者——
    # 改成每帧用独立 <iframe> 太重，这里依靠 CSS 变量 + 逐帧 <style> 的顺序，
    # 实测同一套选择器下只有最后一个主题生效，所以改为逐张渲染。
    return keys


def build_one(key):
    th = themes.get(key)
    mf.CUR_THEME = key
    body = mf.frame(SAMPLE, True, 20, land=False)
    css = (mf.CSS.replace('__VARS__', themes.var_block(key))
                   .replace('__BG__', th['bg'])
                   .replace('__EXTRA__', th['extra']))
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<style>%s</style></head><body>%s</body></html>' % (css, body))


def main():
    os.makedirs(THUMB, exist_ok=True)
    os.makedirs(SHOT, exist_ok=True)
    os.makedirs(TMP_FRAMES, exist_ok=True)
    from PIL import Image

    keys = list(themes.ORDER)
    made = []
    for k in keys:
        html = build_one(k)
        io.open(TMP_HTML, 'w', encoding='utf-8').write(html)
        for f in os.listdir(TMP_FRAMES):
            os.remove(os.path.join(TMP_FRAMES, f))
        r = subprocess.run([sys.executable, os.path.join(HERE, 'shot_py.py'),
                            TMP_HTML, TMP_FRAMES],
                           capture_output=True, text=True, encoding='utf-8',
                           errors='ignore')
        src = os.path.join(TMP_FRAMES, 'q-1.png')
        if not os.path.exists(src):
            print('  失败', k, (r.stderr or r.stdout or '')[-200:])
            continue
        im = Image.open(src).convert('RGB')
        im.save(os.path.join(SHOT, '%s.png' % k))
        im.resize((270, 480), Image.LANCZOS).save(
            os.path.join(THUMB, '%s.jpg' % k), quality=86)
        made.append(k)
        print('  %-12s -> thumb/%s.jpg  shot/%s.png' % (k, k, k))

    for p in (TMP_HTML,):
        if os.path.exists(p):
            os.remove(p)
    print('共 %d 张' % len(made))


if __name__ == '__main__':
    main()
