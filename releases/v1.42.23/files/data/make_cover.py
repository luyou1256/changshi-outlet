# -*- coding: utf-8 -*-
"""生成每期的竖版（3:4）和横版（4:3）封面海报。

由 pipeline 第 5 步调用，输出到该期文件夹：
  竖版.png  1080×1440（3:4）
  横版.png  1440×1080

版式（2026-12-16 用户定）：
  世界之最        ← 主题，尽量大
  快问快答        ← 固定词
  第一期          ← 期号
  日军罪行篇      ← 限定标签（EP_TAG 有值才出现，2026-12-29 用户定）：标签 + 「篇」，
                    带描边胶囊样式，放在期号下面；多个标签用「·」连接
  看看你能答对几题 ← 随机开头语，自适应字号，保证一行
没传 EP_TAG（只输入主题）时版式、字号跟原来完全一样。

海报不管视频里的界面留白（不用给右侧按钮、底部文案让位），文字铺满居中。
背景、字体、颜色跟所选的视频主题一致（themes.py 的变量）。
截图复用 shot_py.py（选 .q 元素按 rect 截），不引入 playwright。
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bg as bgmod
import opening
import settings
import themes

PORT_W, PORT_H = 1080, 1440   # 竖版 3:4（2026-12-17 用户更正，不是 9:16）
LAND_W, LAND_H = 1440, 1080

CSS_TPL = """
:root{--sans:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#000;font-family:var(--sans);display:flex;flex-direction:column;align-items:center;gap:24px}
.q{position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;
background-size:100%% 100%%;background-repeat:no-repeat;flex:0 0 auto}
.q.port{width:%dpx;height:%dpx}
.q.land{width:%dpx;height:%dpx}
.cv{position:relative;z-index:2;display:flex;flex-direction:column;align-items:center;
text-align:center;width:100%%;padding:0 70px}
.c1,.c2,.c3{font-weight:800;line-height:1.18;letter-spacing:.03em;white-space:nowrap}
.c1{color:var(--stem)}
.c2{color:var(--acc)}
.c3{color:var(--stem)}
.c4{margin-top:2.2vmin;font-weight:600;line-height:1.3;color:var(--acc);white-space:nowrap}
.c5{margin-top:1.5vmin;display:inline-block;padding:.02em .5em .08em;border:.07em solid var(--acc);
border-radius:999px;color:var(--acc);font-weight:800;line-height:1.12;letter-spacing:.08em;white-space:nowrap}
""" % (PORT_W, PORT_H, LAND_W, LAND_H)


def _size_for(text, avail, cap):
    """按字数算一行放得下的字号：可用宽度 ÷ 字数，封顶 cap。"""
    n = max(len(text or ''), 1)
    return int(min(cap, avail // n))


def build_html(theme_key, t1, t2, t3, t4, tag_line=''):
    th = themes.get(theme_key)
    bgval = th['bg']
    # 主题背景是按 1080×1920 画的 SVG。竖版封面 3:4、横版 4:3 都跟它比例不同，
    # 不强制拉伸会保持比例居中——竖版两侧露黑边、横版上下留黑（2026-12-19 用户发现）。
    # 两张都注入 preserveAspectRatio=none 铺满。
    def _stretch(v):
        return v.replace('%3Csvg', '%3Csvg%20preserveAspectRatio%3D%27none%27', 1) \
            if '%3Csvg' in v else v
    bg_port = _stretch(bgval)
    bg_land = _stretch(bgval)
    # url("...") 里的双引号会把内联 style 属性截断，换单引号
    bg_port = bg_port.replace('"', "'")
    bg_land = bg_land.replace('"', "'")

    # 竖版：宽 1080，左右各留 70，可用 940；标题按最长一行定字号
    # 有「XXX篇」这一行时整体多一行，标题和开头语字号略收一点，别顶到边
    has_tag = bool(tag_line)
    long_title = max(len(t1), len(t2), len(t3))
    s_port = _size_for('字' * long_title, 940, 200 if has_tag else 230)
    s_land = _size_for('字' * long_title, 1300, 172 if has_tag else 200)
    s4_port = _size_for(t4, 940, 104 if has_tag else 116) if t4 else 0
    s4_land = _size_for(t4, 1300, 84 if has_tag else 96) if t4 else 0
    s5_port = _size_for(tag_line, 780, 98) if has_tag else 0
    s5_land = _size_for(tag_line, 900, 82) if has_tag else 0

    def block(s1, s4, s5):
        t5_html = ('<div class="c5" style="font-size:%dpx">%s</div>' % (s5, tag_line)) if tag_line else ''
        t4_html = ('<div class="c4" style="font-size:%dpx">%s</div>' % (s4, t4)) if t4 else ''
        return ('<div class="cv">'
                '<div class="c1" style="font-size:%dpx">%s</div>'
                '<div class="c2" style="font-size:%dpx">%s</div>'
                '<div class="c3" style="font-size:%dpx">%s</div>'
                '%s%s</div>') % (s1, t1, s1, t2, s1, t3, t5_html, t4_html)

    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<style>%s:root{%s}</style></head><body>'
            '<article class="q port" style="background-image:%s">%s</article>'
            '<article class="q land" style="background-image:%s">%s</article>'
            '</body></html>') % (
        CSS_TPL, themes.var_block(theme_key),
        bg_port, block(s_port, s4_port, s5_port),
        bg_land, block(s_land, s4_land, s5_land))


def main():
    topic = (os.environ.get('TOPIC') or '').strip()
    ep = int(os.environ.get('EP_NO') or 1)
    tail = (os.environ.get('OPENING_TAIL') or '').strip()
    if not topic:
        print('没有主题，封面跳过')
        return

    # 主题 key：优先 THEME，否则跟当前背景一致
    theme_key = (os.environ.get('THEME') or '').strip()
    if theme_key not in themes.THEMES:
        theme_key = bgmod.load().get('style') or 'ink'
        if theme_key not in themes.THEMES:
            theme_key = 'ink'

    t1 = topic
    t2 = '快问快答'
    t3 = '第%s期' % opening.cn_num(ep)
    # 限定标签（只输入主题时没有）：显示成「标签篇」，多个标签用「·」连
    raw_tag = (os.environ.get('EP_TAG') or '').strip()
    _parts = [p.strip() for p in raw_tag.replace('，', ',').replace('、', ',').split(',') if p.strip()]
    tag_line = ('·'.join(_parts) + '篇') if _parts else ''

    # 输出目录 = 这一期的文件夹（跟视频同目录）
    vname = os.environ.get('VIDEO_NAME') or 'out.mp4'
    sub = os.environ.get('EP_SUBDIR') or ''
    outdir = os.path.dirname(settings.video_path(vname, sub))
    os.makedirs(outdir, exist_ok=True)

    html_path = os.path.join(tempfile.gettempdir(), 'cover_%d.html' % os.getpid())
    tmp_frames = tempfile.mkdtemp(prefix='cover_frames_')
    try:
        io.open(html_path, 'w', encoding='utf-8').write(build_html(theme_key, t1, t2, t3, tail, tag_line))
        # 不能 subprocess 调 shot_py：服务进程内再起一层 Python 子进程会 rc=5 被拦。
        # 直接在同一进程里调 shot_py.main()（它内部起 Chrome 是允许的）。
        import shot_py
        _argv = sys.argv
        sys.argv = ['shot_py.py', html_path, tmp_frames]
        try:
            shot_py.main()
        finally:
            sys.argv = _argv
        q1 = os.path.join(tmp_frames, 'q-1.png')
        q2 = os.path.join(tmp_frames, 'q-2.png')
        if not (os.path.exists(q1) and os.path.exists(q2)):
            print('封面截图失败：没有产出 q-1/q-2')
            return
        shutil.copy(q1, os.path.join(outdir, '竖版.png'))
        shutil.copy(q2, os.path.join(outdir, '横版.png'))
        print('封面：%s 竖版.png / 横版.png%s' % (outdir, ('（标签：%s）' % tag_line) if tag_line else ''))
    finally:
        try:
            os.remove(html_path)
        except OSError:
            pass
        shutil.rmtree(tmp_frames, ignore_errors=True)


if __name__ == '__main__':
    main()
