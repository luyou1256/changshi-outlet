# -*- coding: utf-8 -*-
"""打开抖音搜索页，抓"快问快答"结果卡片（标题/作者/点赞）并截图。"""
import io, json, os, re, sys, time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '_dy_search')
os.makedirs(OUT, exist_ok=True)
KW = '快问快答'

with sync_playwright() as p:
    b = p.chromium.launch(channel='msedge', headless=True,
                          args=['--disable-blink-features=AutomationControlled'])
    ctx = b.new_context(viewport={'width': 1440, 'height': 900},
                        locale='zh-CN',
                        user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
    pg = ctx.new_page()
    url = 'https://www.douyin.com/search/%s?type=video' % KW
    print('goto', url, flush=True)
    pg.goto(url, wait_until='domcontentloaded', timeout=60000)
    time.sleep(6)
    # 往下滚两屏，触发懒加载
    for _ in range(2):
        pg.mouse.wheel(0, 1800)
        time.sleep(2)
    pg.screenshot(path=os.path.join(OUT, 'search.png'), full_page=False)
    txt = pg.inner_text('body')
    io.open(os.path.join(OUT, 'body.txt'), 'w', encoding='utf-8').write(txt)
    print('BODY_LEN', len(txt), flush=True)
    print(txt[:1500], flush=True)
    b.close()
