# -*- coding: utf-8 -*-
"""把每套风格渲染成一张 1080×1920 预览图，叠上抖音界面。

预览必须等于真实输出：直接用 make_frames 的 CSS 和 frame() 渲染，
不拿 AI 生成图糊弄——AI 画的选项框跟实际排出来的不是一回事。
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_frames as mf
import themes

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'previews')
TMP = os.path.join(HERE, '_theme_tmp.html')

os.environ.setdefault('TOPIC', '秦始皇')   # 预览图统一用这个主题，方便看底纹效果

SAMPLE = {
    't': 'choice', 'no': '02', 'topic': '人物',
    'stem': '史书中对嬴政的称呼主要是什么？',
    'opts': ['秦孝公', '秦王政', '秦庄襄王', '秦穆公'],
    'ans': 'B',
    'expl': '嬴政为嬴姓，名政，史书多称其为秦王政或始皇帝。',
}

# 抖音右侧那排按钮和底部文案区。位置按 1080×1920 真机截图反推：
# 按钮中心在 x≈970，从 y≈1000 往下排；底部文案从 y≈1650 起。
DY = """
<div class="dy{DYCLS}">
  <div class="dy-right">
    <div class="dy-avatar"><span>+</span></div>
    <div class="dy-btn">
      <svg viewBox="0 0 24 24"><path d="M12 21s-8-5.3-8-11a4.6 4.6 0 0 1 8-2.9A4.6 4.6 0 0 1 20 10c0 5.7-8 11-8 11z" fill="currentColor" stroke="none"/></svg>
      <i>5</i>
    </div>
    <div class="dy-btn">
      <svg viewBox="0 0 24 24"><path d="M4 4h16v12H8l-4 4z" fill="currentColor" stroke="none"/></svg>
      <i>12</i>
    </div>
    <div class="dy-btn">
      <svg viewBox="0 0 24 24"><path d="M12 3l2.7 5.7 6.3.9-4.6 4.4 1.1 6.2L12 17.3 6.5 20.2l1.1-6.2L3 9.6l6.3-.9z" fill="currentColor" stroke="none"/></svg>
      <i>86</i>
    </div>
    <div class="dy-btn">
      <svg viewBox="0 0 24 24"><path d="M4 12l16-8-6 16-2.4-6z" fill="currentColor" stroke="none"/></svg>
      <i>分享</i>
    </div>
    <div class="dy-disc">
      <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="2.8" fill="currentColor" stroke="none"/></svg>
    </div>
  </div>
  <div class="dy-bottom">
    <div class="dy-name">@常识快问</div>
    <div class="dy-desc">本期是秦始皇知识点，20题纯享版，他本名到底叫什么</div>
    <div class="dy-music">♪ 原声 · 常识快问</div>
  </div>
  <div class="dy-progress"><i></i></div>
</div>
"""

DY_CSS = """
.dy{position:absolute;inset:0;pointer-events:none;color:#fff;
 --dys:0 2px 6px rgba(0,0,0,.55);
 font-family:"Noto Sans SC","PingFang SC","Microsoft YaHei",sans-serif}
/* 浅色底上白图标等于隐形，换成深色字 + 浅色描边投影 */
.dy.light{color:#16181c;--dys:0 1px 4px rgba(255,255,255,.85)}
.dy svg{width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:2;
 stroke-linejoin:round;stroke-linecap:round}
.dy-right{position:absolute;right:30px;bottom:330px;width:120px;
 display:flex;flex-direction:column;align-items:center;gap:34px}
.dy-avatar{width:100px;height:100px;border-radius:50%;background:#4b5563;
 border:3px solid currentColor;position:relative;display:flex;align-items:center;
 justify-content:center;color:#fff;font-size:34px}
.dy-avatar span{position:absolute;bottom:-14px;left:50%;transform:translateX(-50%);
 width:38px;height:38px;border-radius:50%;background:#fe2c55;display:flex;
 align-items:center;justify-content:center;font-size:26px;line-height:1;
 border:2px solid #fff;color:#fff}
.dy-btn{display:flex;flex-direction:column;align-items:center;gap:8px;
 filter:drop-shadow(0 2px 5px var(--dys))}
.dy-btn svg{width:62px;height:62px}
.dy-btn i{font-style:normal;font-size:24px;font-weight:600;text-shadow:var(--dys)}
.dy-disc{width:92px;height:92px;margin-top:6px;filter:drop-shadow(0 2px 6px var(--dys))}
.dy-bottom{position:absolute;left:56px;right:210px;bottom:190px}
.dy-name{font-size:32px;font-weight:700;margin-bottom:14px;text-shadow:var(--dys)}
.dy-desc{font-size:29px;line-height:1.45;margin-bottom:14px;text-shadow:var(--dys)}
.dy-music{font-size:25px;opacity:.92;text-shadow:var(--dys)}
.dy-progress{position:absolute;left:0;right:0;bottom:26px;height:4px;
 background:rgba(128,128,128,.35)}
.dy-progress i{display:block;width:22%;height:100%;background:currentColor}
"""

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<style>%s
html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#000}
.stage{position:relative;width:1080px;height:1920px}
%s
</style></head><body><div class="stage">%s%s</div></body></html>"""


def build(theme):
    th = themes.get(theme)
    css = (mf.CSS.replace('__VARS__', themes.var_block(theme))
                   .replace('__BG__', th['bg'])
                   .replace('__EXTRA__', th['extra']))
    body = mf.frame(SAMPLE, True, 20)
    dy = DY.replace('{DYCLS}', '' if th.get('dy') == 'dark' else ' light')
    return PAGE % (css, DY_CSS, body, dy)


def main():
    from playwright.sync_api import sync_playwright
    os.makedirs(OUT, exist_ok=True)
    made = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel='msedge', headless=True,
                              args=['--no-proxy-server'])
        pg = b.new_page(viewport={'width': 1080, 'height': 1920},
                        device_scale_factor=1)
        for i, key in enumerate(themes.ORDER, 1):
            html = build(key)
            io.open(TMP, 'w', encoding='utf-8').write(html)
            pg.goto('file:///' + TMP.replace('\\', '/'), wait_until='load')
            pg.wait_for_timeout(450)
            name = ('%d-%s.png' % (i, themes.get(key)['name'].split('（')[0])).replace(' ', '')
            pg.screenshot(path=os.path.join(OUT, name))
            made.append((key, name))
            print('  %-11s -> %s' % (key, name))
        b.close()
    if os.path.exists(TMP):
        os.remove(TMP)
    print('共 %d 张，输出 %s' % (len(made), OUT))
    return made


if __name__ == '__main__':
    main()
