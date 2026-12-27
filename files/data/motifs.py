# -*- coding: utf-8 -*-
"""主题小图标：手写的 SVG，一格 100×100。

为什么不用 AI 生成：试了五个（兵马俑、竹简、鼎、唐三彩马、毛笔砚台），
只有铜鼎能用——竹简认不出、马被填成一团、笔杆是实心的。AI 画简笔画
命中率约三成，五十个要调一百多次还未必统一。手写 SVG 的好处是线宽、
圆角、留白全一样，颜色走 currentColor，八套主题随便染。

用法：
    icon('ding')            -> '<svg …>…</svg>'
    icon('ding', size=120)  -> 带宽高
"""
import io
import os

VIEW = 100
STROKE = 6.5      # 100 格里的线宽，缩到 120px 时约 8px，够粗

# 每个都是一段 path/基本图形的字符串，画在 100×100 里
P = {
    # 鼎：口沿 + 圆腹 + 双耳 + 三足
    'ding': """
<path d="M20 36h60"/>
<path d="M28 36v22c0 12 10 20 22 20s22-8 22-20V36"/>
<path d="M28 36v-14h-7M72 36v-14h7"/>
<path d="M38 78v10M62 78v10M50 80v12"/>
""",
    # 竹简：竖条 + 两道编绳
    'bamboo': """
<rect x="22" y="20" width="56" height="62" rx="6"/>
<path d="M36 20v62M50 20v62M64 20v62"/>
<path d="M22 40h56M22 62h56"/>
""",
    # 铜钱：外圆内方
    'coin': """
<circle cx="50" cy="50" r="30"/>
<rect x="39" y="39" width="22" height="22" rx="3"/>
""",
    # 印章：方印 + 内文横线
    'seal': """
<path d="M41 20h18v10H41z"/>
<rect x="24" y="30" width="52" height="42" rx="4"/>
<path d="M18 78h64"/>
<path d="M38 45h24M38 57h14"/>
""",
    # 卷轴：上下轴 + 中间纸
    'scroll': """
<path d="M20 24h60M20 78h60"/>
<path d="M16 18v12M84 18v12M16 72v12M84 72v12"/>
<path d="M34 24v54M66 24v54"/>
<path d="M34 24h32"/>
""",
    # 毛笔：斜杆 + 笔尖
    'brush': """
<path d="M66 20l14 14-32 32-14-14z"/>
<path d="M34 52l14 14-10 10H20z"/>
""",
    # 编钟：钟体 + 悬挂
    'bell': """
<path d="M50 18v8"/>
<path d="M34 62c0-16 4-30 16-36 12 6 16 20 16 36z"/>
<path d="M32 62h36"/>
<path d="M42 70v6M58 70v6"/>
""",
    # 长城：城墙 + 垛口
    'wall': """
<path d="M14 74V46h10v-8h10v8h12v-8h10v8h12v-8h10v8h10v28z"/>
<path d="M14 60h72"/>
""",
    # 山：三座峰
    'mount': """
<path d="M12 76l22-34 14 20 12-16 28 30z"/>
<path d="M34 42l6 9 5-4"/>
""",
    # 团扇：扇面 + 柄
    'fan': """
<path d="M28 42a22 22 0 0 1 44 0z"/>
<path d="M50 42v34M42 80h16"/>
""",
    # 书卷（摊开的书）
    'book': """
<path d="M50 34c-8-6-20-8-28-6v44c8-2 20 0 28 6 8-6 20-8 28-6V28c-8-2-20 0-28 6z"/>
<path d="M50 34v44"/>
""",

    # ── 历史 / 人物 / 文化 ──
    'crown': """
<path d="M26 62V36l12 11 12-17 12 17 12-11v26z"/>
<path d="M26 62h48M38 68h24"/>
""",
    'sword': """
<path d="M50 12v44"/>
<path d="M42 56h16"/>
<path d="M45 56v20h10V56"/>
<path d="M50 76v12"/>
""",
    'lantern': """
<ellipse cx="50" cy="54" rx="22" ry="24"/>
<path d="M50 30V18M42 18h16"/>
<path d="M28 54h44"/>
<path d="M42 78h16M50 78v12"/>
""",
    'vase': """
<path d="M43 16h14v9c9 5 14 14 14 25 0 15-9 25-21 25s-21-10-21-25c0-11 5-20 14-25z"/>
<path d="M36 52h28"/>
""",
    'mirror': """
<circle cx="50" cy="46" r="27"/>
<circle cx="50" cy="46" r="9"/>
<path d="M50 73v15M40 80h20"/>
""",
    'abacus': """
<rect x="16" y="24" width="68" height="52" rx="5"/>
<path d="M16 44h68"/>
<path d="M28 24v52M40 24v52M52 24v52M64 24v52"/>
<circle cx="28" cy="34" r="3"/><circle cx="40" cy="34" r="3"/>
<circle cx="52" cy="56" r="3"/><circle cx="64" cy="56" r="3"/>
""",
    'teapot': """
<path d="M30 54h40v10c0 9-8 14-20 14s-20-5-20-14z"/>
<path d="M36 54v-9h28v9"/>
<path d="M41 45v-7h18v7"/>
<path d="M70 58c9 0 11 11 2 14"/>
""",
    'jade': """
<circle cx="50" cy="52" r="26"/>
<circle cx="50" cy="52" r="10"/>
<path d="M50 26v-9"/>
""",

    # ── 地理 / 国情 ──
    'globe': """
<circle cx="50" cy="50" r="29"/>
<ellipse cx="50" cy="50" rx="12" ry="29"/>
<path d="M21 50h58M26 32h48M26 68h48"/>
""",
    'map': """
<path d="M16 30l22-9 24 9 22-9v49l-22 9-24-9-22 9z"/>
<path d="M38 21v49M62 30v49"/>
""",
    'compass': """
<circle cx="50" cy="50" r="28"/>
<path d="M50 27l9 23-9 23-9-23z"/>
""",
    'cloud': """
<path d="M28 56a13 13 0 011-24 17 17 0 0131-3 13 13 0 013 27z"/>
<path d="M34 68v10M48 68v14M62 68v10"/>
""",
    'river': """
<path d="M8 26c11 0 11 9 22 9s11-9 22-9 11 9 22 9 11-9 18-9"/>
<path d="M8 50c11 0 11 9 22 9s11-9 22-9 11 9 22 9 11-9 18-9"/>
<path d="M8 74c11 0 11 9 22 9s11-9 22-9 11 9 22 9 11-9 18-9"/>
""",
    'volcano': """
<path d="M12 78l24-42 7 11 7-11 24 42z"/>
<path d="M36 36c2-9 8-13 10-20 3 8 9 11 11 20"/>
""",
    'tree': """
<circle cx="50" cy="36" r="21"/>
<path d="M50 57v23M35 84h30"/>
""",
    'sun': """
<circle cx="50" cy="50" r="18"/>
<path d="M50 18v-8M50 82v8M18 50h-8M82 50h8M27 27l-6-6M73 73l6 6M73 27l6-6M27 73l-6 6"/>
""",
    'snow': """
<path d="M50 14v72M19 32l62 36M81 32L19 68"/>
<path d="M50 26l-7-7M50 26l7-7M50 74l-7 7M50 74l7 7"/>
""",
    'island': """
<path d="M10 74h80"/>
<path d="M28 74c0-14 10-23 22-23s22 9 22 23"/>
<path d="M50 51V26M50 26l-9 9M50 26l9 9"/>
""",
    'bridge': """
<path d="M12 72h76"/>
<path d="M18 72c0-25 14-40 32-40s32 15 32 40"/>
<path d="M30 72V54M50 72V32M70 72V54"/>
""",
    'tower': """
<path d="M50 12l-6 12h12z"/>
<path d="M38 90V52l12-16 12 16v38z"/>
<path d="M32 90h36"/>
<path d="M42 66h16"/>
""",


    # ── 科学 / 物理 / 化学 / 生物 / 数学 ──
    'atom': """
<circle cx="50" cy="50" r="7" fill="currentColor" stroke="none"/>
<ellipse cx="50" cy="50" rx="34" ry="13"/>
<ellipse cx="50" cy="50" rx="34" ry="13" transform="rotate(60 50 50)"/>
<ellipse cx="50" cy="50" rx="34" ry="13" transform="rotate(120 50 50)"/>
""",
    'flask': """
<path d="M41 16h18v17l14 39c2 6-2 10-8 10H35c-6 0-10-4-8-10l14-39z"/>
<path d="M33 58h34"/>
""",
    'tube': """
<path d="M38 14h24v60a12 12 0 01-24 0z"/>
<path d="M38 30h24"/>
""",
    'gear': """
<circle cx="50" cy="50" r="24"/>
<rect x="42" y="14" width="16" height="12" rx="2"/>
<rect x="42" y="74" width="16" height="12" rx="2"/>
<rect x="14" y="42" width="12" height="16" rx="2"/>
<rect x="74" y="42" width="12" height="16" rx="2"/>
<circle cx="50" cy="50" r="8"/>
""",
    'magnet': """
<path d="M30 20v36a20 20 0 0040 0V20"/>
<path d="M30 20h14v36M70 20H56v36"/>
""",
    'bulb': """
<circle cx="50" cy="40" r="22"/>
<path d="M41 60h18M43 70h14M46 80h8"/>
""",
    'battery': """
<rect x="18" y="34" width="54" height="32" rx="5"/>
<path d="M72 44h8v12h-8"/>
<path d="M34 50h14M41 43v14"/>
""",
    'lens': """
<circle cx="44" cy="44" r="24"/>
<path d="M61 61l21 21"/>
""",
    'micro': """
<path d="M42 14h14v26H42z"/>
<path d="M32 52h24"/>
<path d="M32 52c0 12 9 20 20 20"/>
<path d="M24 84h52"/>
<path d="M54 72v12"/>
<path d="M42 66l-8 18"/>
""",
    'cell': """
<path d="M22 48c-5-15 7-27 24-28s31 8 32 23c1 15-11 27-27 28S26 62 22 48z"/>
<circle cx="44" cy="44" r="9"/>
<circle cx="63" cy="58" r="4"/>
""",
    'dna': """
<path d="M34 14c0 19 32 19 32 36S34 68 34 86"/>
<path d="M66 14c0 19-32 19-32 36s32 18 32 36"/>
<path d="M37 30h26M37 70h26"/>
""",
    'leaf': """
<path d="M50 16C28 26 20 52 28 76c22 6 46-6 48-32 0-14-10-24-26-28z"/>
<path d="M28 76l22-32"/>
""",
    'rocket': """
<path d="M50 12c11 9 16 21 16 33v22H34V45c0-12 5-24 16-33z"/>
<path d="M34 67l-9 15 13-4M66 67l9 15-13-4"/>
<circle cx="50" cy="38" r="7"/>
""",
    'satellite': """
<rect x="42" y="40" width="16" height="22" rx="2"/>
<rect x="12" y="45" width="24" height="12"/>
<rect x="64" y="45" width="24" height="12"/>
<path d="M50 40V28"/>
<path d="M39 28h22l-11-12z"/>
""",
    'screen': """
<rect x="12" y="22" width="76" height="50" rx="4"/>
<path d="M50 72v9M33 84h34"/>
""",
    'chip': """
<rect x="30" y="30" width="40" height="40" rx="4"/>
<path d="M40 18v12M50 18v12M60 18v12M40 70v12M50 70v12M60 70v12"/>
<path d="M18 40h12M18 50h12M18 60h12M70 40h12M70 50h12M70 60h12"/>
""",
    'ruler': """
<rect x="10" y="40" width="80" height="20" rx="3"/>
<path d="M24 40v8M36 40v13M48 40v8M60 40v13M72 40v8"/>
""",
    'triangle': """
<path d="M20 78V22l60 56z"/>
<path d="M32 78V50M44 78V64"/>
""",
    'compasses': """
<circle cx="50" cy="16" r="6"/>
<path d="M50 22L33 82M50 22l17 60"/>
<path d="M40 56h20"/>
""",
    'balance': """
<path d="M50 16v62M32 84h36"/>
<path d="M22 30h56"/>
<path d="M22 30l-9 20h18zM78 30l-9 20h18z"/>
""",
    'thermo': """
<path d="M43 16h14v42a11 11 0 01-14 0z"/>
<path d="M50 22v38"/>
<circle cx="50" cy="70" r="11"/>
""",
    'telescope': """
<path d="M18 66l34-28 28 22-34 28z"/>
<circle cx="82" cy="30" r="7"/>
<path d="M36 76l-9 12M52 78l3 10"/>
""",

    # ── 诗词 / 文学 / 音乐 / 影视 ──
    'guqin': """
<path d="M10 50c22-7 58-7 80 0v8c-22 7-58 7-80 0z"/>
<path d="M22 52h56"/>
<circle cx="34" cy="54" r="2"/><circle cx="66" cy="54" r="2"/>
""",
    'pipa': """
<path d="M50 86c-12 0-20-9-20-21 0-13 9-19 11-28V12h18v25c2 9 11 15 11 28 0 12-8 21-20 21z"/>
<path d="M44 46h12M50 46v10"/>
""",
    'drum': """
<ellipse cx="50" cy="36" rx="28" ry="10"/>
<path d="M22 36v28c0 6 12 10 28 10s28-4 28-10V36"/>
<path d="M30 24l-8-11M70 24l8-11"/>
""",
    'note': """
<path d="M40 66V26l28-7v40"/>
<ellipse cx="32" cy="68" rx="10" ry="7"/>
<ellipse cx="60" cy="60" rx="10" ry="7"/>
""",
    'piano': """
<rect x="10" y="34" width="80" height="34" rx="3"/>
<path d="M26 34v34M42 34v34M58 34v34M74 34v34"/>
<path d="M18 34v21M34 34v21M50 34v21M66 34v21"/>
""",
    'mic': """
<rect x="42" y="14" width="16" height="32" rx="8"/>
<path d="M30 42c0 12 9 20 20 20s20-8 20-20"/>
<path d="M50 62v14M40 78h20"/>
""",
    'film': """
<rect x="12" y="26" width="76" height="48" rx="4"/>
<path d="M26 26v48M74 26v48"/>
<circle cx="20" cy="36" r="3"/><circle cx="20" cy="50" r="3"/><circle cx="20" cy="64" r="3"/>
<circle cx="80" cy="36" r="3"/><circle cx="80" cy="50" r="3"/><circle cx="80" cy="64" r="3"/>
""",
    'camera': """
<rect x="12" y="32" width="76" height="46" rx="6"/>
<circle cx="50" cy="55" r="14"/>
<path d="M36 32l6-9h16l6 9"/>
""",
    'letter': """
<rect x="12" y="26" width="76" height="48" rx="4"/>
<path d="M12 30l38 26 38-26"/>
""",
    'kite': """
<path d="M50 10l26 30-26 30-26-30z"/>
<path d="M50 70v10M44 84h12"/>
<path d="M50 40l-9 9M50 40l9 9"/>
""",
    'wine': """
<path d="M26 22h48l-7 32c-2 10-10 14-17 14s-15-4-17-14z"/>
<path d="M50 68v14M36 82h28"/>
""",
    'zheshan': """
<path d="M50 80L24 36a30 30 0 0152 0z"/>
<path d="M50 80L38 34M50 80V28M50 80l12-46"/>
""",
    'inkstone': """
<rect x="18" y="36" width="64" height="34" rx="7"/>
<ellipse cx="38" cy="53" rx="12" ry="8"/>
""",
    'brushstand': """
<path d="M20 72h60"/>
<path d="M28 72V50M50 72V34M72 72V50"/>
<path d="M22 50c6-7 16-7 22 0M56 34c6-7 16-7 22 0"/>
""",
    'poem': """
<rect x="34" y="12" width="32" height="76" rx="3"/>
<path d="M44 24v52M56 24v52"/>
""",


    # ── 科目一 / 交通 ──
    'light': """
<rect x="35" y="10" width="30" height="62" rx="10"/>
<circle cx="50" cy="24" r="6"/><circle cx="50" cy="41" r="6"/><circle cx="50" cy="58" r="6"/>
<path d="M50 72v12M41 86h18"/>
""",
    'zebra': """
<path d="M26 26L14 78M44 26L32 78M62 26L50 78M80 26L68 78"/>
""",
    'wheel': """
<circle cx="50" cy="50" r="30"/>
<circle cx="50" cy="50" r="10"/>
<path d="M50 60v20M32 38l12 12M68 38L56 50"/>
""",
    'speed': """
<circle cx="50" cy="50" r="31"/>
<circle cx="50" cy="50" r="22"/>
<path d="M32 50h36"/>
""",
    'parking': """
<rect x="26" y="14" width="48" height="72" rx="8"/>
<path d="M40 32v36M40 32h13a10 10 0 010 20H40"/>
""",
    'gas': """
<rect x="22" y="18" width="36" height="64" rx="4"/>
<path d="M58 40h10v22a6 6 0 0012 0V34l-9-9"/>
<path d="M30 30h20v14H30z"/>
""",
    'car': """
<path d="M16 58V44l10-14h48l10 14v14"/>
<rect x="12" y="56" width="76" height="16" rx="5"/>
<circle cx="30" cy="78" r="7"/><circle cx="70" cy="78" r="7"/>
""",
    'bike': """
<circle cx="26" cy="64" r="15"/>
<circle cx="74" cy="64" r="15"/>
<path d="M26 64l13-25h22l13 25"/>
<path d="M39 39l11 25M61 39l-11 25"/>
<path d="M50 39V26h12"/>
""",
    'walk': """
<circle cx="52" cy="18" r="8"/>
<path d="M52 26v22l-11 16M52 48l11 16"/>
<path d="M42 34l-10 6M62 34l10 10"/>
""",
    'warn': """
<path d="M50 14l35 62H15z"/>
<path d="M50 36v16M50 60v5"/>
""",
    'prohib': """
<circle cx="50" cy="50" r="30"/>
<path d="M29 29l42 42"/>
""",
    'tunnel': """
<path d="M14 80V52a36 36 0 0172 0v28"/>
<path d="M30 80V52a20 20 0 0140 0v28"/>
""",
    'highway': """
<path d="M18 86L40 14M82 86L60 14"/>
<path d="M50 28v9M50 46v9M50 64v9"/>
""",
    'fuel': """
<path d="M16 78V42a34 34 0 0168 0v36"/>
<path d="M50 78V54"/>
<path d="M50 54l15-15"/>
<circle cx="50" cy="54" r="4"/>
""",
    'helmet': """
<path d="M18 60a32 32 0 0164 0v8H18z"/>
<path d="M18 60h64"/>
<path d="M34 68v12h30"/>
""",
    'hydrant': """
<rect x="34" y="28" width="32" height="50" rx="7"/>
<path d="M26 42h48M26 58h48"/>
<path d="M42 28V16h16v12"/>
<path d="M34 78h32"/>
""",
    'cross': """
<path d="M42 14h16v28h28v16H58v28H42V58H14V42h28z"/>
""",
    'school': """
<path d="M14 46L50 20l36 26"/>
<rect x="22" y="46" width="56" height="34"/>
<path d="M42 80V62h16v18"/>
<path d="M80 20v16h12"/>
""",

    # ── 法律 / 经济 / 生活 ──
    'gavel': """
<rect x="28" y="22" width="36" height="15" rx="3" transform="rotate(-40 46 30)"/>
<path d="M38 46l14 14"/>
<path d="M18 84h64M26 76h46"/>
""",
    'money': """
<rect x="10" y="32" width="80" height="38" rx="4"/>
<circle cx="50" cy="51" r="10"/>
<path d="M22 42v18M78 42v18"/>
""",
    'house': """
<path d="M14 48L50 20l36 28"/>
<rect x="24" y="48" width="52" height="34"/>
<path d="M42 82V64h16v18"/>
""",
    'pill': """
<rect x="18" y="38" width="64" height="24" rx="12" transform="rotate(-32 50 50)"/>
<path d="M40 26l20 48"/>
""",
    'key': """
<circle cx="32" cy="32" r="14"/>
<path d="M42 42l38 38"/>
<path d="M66 66l10-10M76 76l10-10"/>
""",
    'clock': """
<circle cx="50" cy="50" r="30"/>
<path d="M50 30v22l15 9"/>
""",
    'mailbox': """
<rect x="28" y="28" width="44" height="52" rx="6"/>
<path d="M28 44h44M72 34h10v14"/>
""",
    'cart': """
<path d="M12 20h10l11 40h40"/>
<circle cx="34" cy="74" r="7"/><circle cx="68" cy="74" r="7"/>
<path d="M30 32h52l-6 28H34"/>
""",
    'cup': """
<path d="M20 28h40v28a15 15 0 01-15 15H35a15 15 0 01-15-15z"/>
<path d="M60 38h9a10 10 0 010 20h-9"/>
<path d="M26 86h46"/>
""",
    'doc': """
<path d="M32 14h26l14 14v58H32z"/>
<path d="M58 14v14h14"/>
<path d="M42 44h20M42 56h20M42 68h12"/>
""",
    'bank': """
<path d="M14 44L50 18l36 26z"/>
<path d="M22 48v28M38 48v28M54 48v28M70 48v28"/>
<path d="M14 82h72"/>
""",
    'shop': """
<path d="M16 36h68l-5 12H21z"/>
<path d="M24 48v32h52V48"/>
<rect x="40" y="58" width="20" height="22"/>
""",

    # 球（体育）
    'ball': """
<circle cx="50" cy="50" r="29"/>
<path d="M21 44h58M30 30l40 40M70 30L30 70"/>
""",

    # 星/北斗
    'star': """
<path d="M50 16l8 22 24 2-18 16 6 24-20-13-20 13 6-24-18-16 24-2z"/>
""",
}

TITLES = {
    'ding': '鼎', 'bamboo': '竹简', 'coin': '铜钱', 'seal': '印章',
    'scroll': '卷轴', 'brush': '毛笔', 'bell': '编钟', 'wall': '长城',
    'mount': '山', 'fan': '团扇', 'book': '书卷', 'star': '星',
    'crown': '冠', 'sword': '剑', 'lantern': '灯笼', 'vase': '瓷瓶',
    'mirror': '铜镜', 'abacus': '算盘', 'teapot': '茶壶', 'jade': '玉佩',
    'globe': '地球', 'map': '地图', 'compass': '指南针', 'cloud': '云雨',
    'river': '河流', 'volcano': '火山', 'tree': '树', 'sun': '太阳',
    'snow': '雪花', 'island': '海岛', 'bridge': '桥', 'tower': '塔',
    'atom': '原子', 'flask': '烧瓶', 'tube': '试管', 'gear': '齿轮',
    'magnet': '磁铁', 'bulb': '灯泡', 'battery': '电池', 'lens': '放大镜',
    'micro': '显微镜', 'cell': '细胞', 'dna': '螺旋', 'leaf': '叶',
    'rocket': '火箭', 'satellite': '卫星', 'screen': '屏幕', 'chip': '芯片',
    'ruler': '尺子', 'triangle': '三角尺', 'compasses': '圆规', 'balance': '天平',
    'thermo': '温度计', 'telescope': '望远镜',
    'guqin': '古琴', 'pipa': '琵琶', 'drum': '鼓', 'note': '音符',
    'piano': '钢琴', 'mic': '麦克风', 'film': '胶片', 'camera': '相机',
    'letter': '信笺', 'kite': '风筝', 'wine': '酒杯', 'zheshan': '折扇',
    'inkstone': '砚台', 'brushstand': '笔架', 'poem': '诗笺',
    'light': '红绿灯', 'zebra': '斑马线', 'wheel': '方向盘', 'speed': '限速',
    'parking': '停车牌', 'gas': '加油机', 'car': '汽车', 'bike': '自行车',
    'walk': '行人', 'warn': '警告', 'prohib': '禁止', 'tunnel': '隧道',
    'highway': '高速', 'fuel': '油表', 'helmet': '头盔', 'hydrant': '消防栓',
    'cross': '十字', 'school': '学校',
    'gavel': '法槌', 'money': '钞票', 'house': '房子', 'pill': '药丸',
    'key': '钥匙', 'clock': '时钟', 'mailbox': '邮筒', 'cart': '购物车',
    'cup': '咖啡杯', 'doc': '文件', 'bank': '银行', 'shop': '商店',
    'ball': '球',
}


def icon(key, size=None, cls=''):
    body = P.get(key)
    if not body:
        return ''
    dim = ' width="%d" height="%d"' % (size, size) if size else ''
    return ('<svg class="mo %s" viewBox="0 0 %d %d"%s fill="none"'
            ' stroke="currentColor" stroke-width="%s" stroke-linecap="round"'
            ' stroke-linejoin="round">%s</svg>') % (cls, VIEW, VIEW, dim, STROKE, body)


def sheet(path=None):
    """把全部图标排成一张对照表，开发时看效果用。"""
    keys = list(P)
    cells = ''.join(
        '<div class="c">%s<i>%s</i></div>' % (icon(k, 176), TITLES.get(k, k))
        for k in keys)
    html = """<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0;background:#16181c;padding:32px;font-family:"Noto Sans SC",sans-serif}
.w{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.c{height:250px;background:#1e2126;border-radius:14px;color:#35C5E0;
   display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px}
.c i{font-style:normal;color:#9aa3ad;font-size:15px}
</style></head><body><div class="w">%s</div></body></html>""" % cells
    p = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), '_motif_sheet.html')
    io.open(p, 'w', encoding='utf-8').write(html)
    return p


if __name__ == '__main__':
    print('图标 %d 个：%s' % (len(P), ' '.join(TITLES.get(k, k) for k in P)))
    print(sheet())
