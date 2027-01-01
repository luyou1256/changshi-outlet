# -*- coding: utf-8 -*-
"""把预览图拼成一个画廊页：网格展示，点开全屏看细节。"""
import io
import os
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'previews')
OUT = os.path.join(HERE, 'themes.html')

files = sorted([f for f in os.listdir(SRC) if f.lower().endswith('.png')])

cards = []
for f in files:
    name = os.path.splitext(f)[0]
    num, _, label = name.partition('-')
    url = 'previews/' + urllib.parse.quote(f)
    cards.append("""  <figure class="card" data-src="%s">
    <div class="shot"><img src="%s" alt="%s"></div>
    <figcaption><b>%s</b><span>%s</span></figcaption>
  </figure>""" % (url, url, label, num, label))

HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>画面风格预览</title>
<style>
  :root{--bg:#0b0d10;--panel:#14181d;--line:#ffffff14;--ink:#f4f5f7;--ink2:#9aa3ad;--ink3:#666e78;
        --hot:#f07b3f}
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:var(--bg);color:var(--ink);min-height:100vh;padding:48px 32px 96px;
       font-family:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif}
  .wrap{max-width:1180px;margin:0 auto}
  header{margin-bottom:32px}
  h1{font-size:26px;font-weight:600;letter-spacing:.02em;margin-bottom:10px}
  header p{color:var(--ink3);font-size:14px;line-height:1.7}
  .grid{display:grid;grid-template-columns:repeat(2,1fr);gap:26px}
  @media(max-width:760px){.grid{grid-template-columns:1fr}}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:16px;
        overflow:hidden;cursor:zoom-in;transition:transform .18s,border-color .18s}
  .card:hover{transform:translateY(-3px);border-color:#ffffff30}
  .shot{aspect-ratio:9/16;overflow:hidden;background:#000}
  .shot img{width:100%;height:100%;object-fit:cover;display:block}
  figcaption{padding:14px 16px 16px;display:flex;align-items:baseline;gap:10px}
  figcaption b{font-size:15px;font-weight:600}
  figcaption span{font-size:12px;color:var(--ink3)}
  .lb{position:fixed;inset:0;background:#05070aee;display:none;align-items:center;
      justify-content:center;padding:32px;z-index:10;cursor:zoom-out}
  .lb.on{display:flex}
  .lb img{max-width:100%;max-height:100%%;object-fit:contain;
          box-shadow:0 20px 60px #0008;border-radius:6px}
  .hint{position:fixed;right:20px;bottom:18px;font-size:12px;color:#ffffff55}
</style></head>
<body><div class="wrap">
<header>
  <h1>画面风格预览</h1>
  <p>点任意一张放大。每张都是 1080×1920 的真实渲染，右侧和底部叠的是抖音界面，不是示意图。</p>
</header>
<div class="grid">
{{CARDS}}
</div></div>
<div class="lb" id="lb"><img alt=""></div>
<div class="hint">点图放大 · 再点关闭</div>
<script>
  const lb = document.getElementById('lb');
  const big = lb.querySelector('img');
  document.querySelectorAll('.card').forEach(c => {
    c.onclick = () => { big.src = c.dataset.src; lb.classList.add('on'); };
  });
  lb.onclick = () => { lb.classList.remove('on'); big.src = ''; };
  document.onkeydown = e => { if (e.key === 'Escape') { lb.classList.remove('on'); big.src = ''; } };
</script>
</body></html>"""
HTML = HTML.replace('{{CARDS}}', '\n'.join(cards))

io.open(OUT, 'w', encoding='utf-8').write(HTML)
print('画廊 %s，%d 张' % (OUT, len(files)))
for f in files:
    print('  ', f)
