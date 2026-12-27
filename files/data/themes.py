# -*- coding: utf-8 -*-
"""画面风格预设。

每套 = 背景 + 一组颜色变量 + 少量额外样式。make_frames 把变量塞进 CSS，
背景铺在 .q 上。

两条硬规矩（2026-11-28 用户提的）：
1. 装饰元素只能待在顶部和底部，绝不能压在题干、选项、解析后面。
   内容区是 y 180~1500、x 90~840，背景里任何图形都不许进这块。
2. 标题和选项必须同一支字体。要楷体就两处都是楷体，靠 --font 变量统一。
"""
import urllib.parse


def svg(body, w=1080, h=1920):
    s = ("<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' "
         "viewBox='0 0 %d %d'>%s</svg>") % (w, h, w, h, body)
    return 'url("data:image/svg+xml;utf8,%s")' % urllib.parse.quote(s)


KAI = '"Kaiti SC","STKaiti","KaiTi",serif'

# ── 剪纸：天蓝天空 + 珊瑚红波浪 + 纸片云（全部在四角） ──────────────
_BG_PAPER = svg("""
<rect width='1080' height='1920' fill='#FBF3E4'/>
<path d='M0 0 H300 L300 88 Q 220 118 150 96 Q 70 74 0 104 Z' fill='#9FD8E3'/>
<path d='M1080 0 V132 L920 0 Z' fill='#F26B5B'/>
<circle cx='52' cy='1858' r='48' fill='#3FB6A8'/>
<circle cx='1030' cy='1806' r='30' fill='#F6C445'/>
<path d='M0 1886 Q 270 1846 540 1874 T 1080 1868 V1920 H0 Z' fill='#F26B5B'/>
""")

# ── 黑板：木框 + 墨绿板面 + 粉笔灰（压到最上最下） ────────────────
_BG_CHALK = svg("""
<rect width='1080' height='1920' fill='#6E5136'/>
<rect x='24' y='24' width='1032' height='1872' rx='12' fill='#25332C'/>
<g opacity='.05' fill='#FFFFFF'>
  <ellipse cx='90' cy='70' rx='130' ry='60'/>
  <ellipse cx='1010' cy='90' rx='110' ry='70'/>
  <ellipse cx='120' cy='1850' rx='140' ry='70'/>
  <ellipse cx='960' cy='1870' rx='120' ry='60'/>
</g>
""")

# ── 中式品牌：米白纸 + 右上朱红印章 + 底部红线 ────────────────────
_BG_SWISS = svg("""
<rect width='1080' height='1920' fill='#F6F2E9'/>
<g fill='#000'>
  <ellipse cx='180' cy='120' rx='220' ry='120' opacity='.022'/>
  <ellipse cx='900' cy='1760' rx='240' ry='130' opacity='.018'/>
</g>
<g transform='translate(892,96) scale(.78)' fill='none' stroke='#B4432E' stroke-width='8' opacity='.75'>
  <path d='M40 0 h64 l40 40 v64 l-40 40 h-64 l-40 -40 v-64 z'/>
  <path d='M56 34 h48 M56 54 h32 M56 74 h44' stroke-width='5'/>
</g>
<path d='M0 1880 H1080' stroke='#B4432E' stroke-width='6' opacity='.3'/>
""")

# ── 新拟态：浅粉底 + 白卡片 ───────────────────────────────────────
_BG_NEU = ('radial-gradient(110% 60% at 20% 0%, #FFF7F3 0%, rgba(255,247,243,0) 58%),'
           'linear-gradient(170deg,#FDEFEA 0%,#FBE8E1 55%,#FDEFEA 100%)')

# ── 剪纸年画：米黄宣纸 + 红边框 + 角花 ────────────────────────────
_BG_NIAN = svg("""
<rect width='1080' height='1920' fill='#F3E6CE'/>
<rect x='30' y='30' width='1020' height='1860' fill='none' stroke='#C8102E' stroke-width='8'/>
<rect x='52' y='52' width='976' height='1816' fill='none' stroke='#C8102E' stroke-width='2'/>
<g fill='#C8102E' opacity='.9'>
  <path d='M30 30 h150 v16 h-134 v134 h-16 z'/>
  <path d='M1050 30 h-150 v16 h134 v134 h16 z'/>
  <path d='M30 1890 h150 v-16 h-134 v-134 h-16 z'/>
  <path d='M1050 1890 h-150 v-16 h134 v-134 h16 z'/>
</g>
""")

# ── 手绘涂鸦：米黄纸 + 手绘框 + 小涂鸦（只在最上最下） ────────────
_BG_DOODLE = svg("""
<rect width='1080' height='1920' fill='#FBF6E9'/>
<rect x='34' y='34' width='1012' height='1852' rx='26' fill='none'
      stroke='#2B2B2B' stroke-width='4' stroke-dasharray='26 14' opacity='.5'/>
<g fill='none' stroke-linecap='round'>
  <path d='M120 128 q 26 -34 52 0' stroke='#F26B5B' stroke-width='7'/>
  <path d='M930 116 l 40 -30 M944 152 l 52 6' stroke='#F5C445' stroke-width='7'/>
  <path d='M880 1812 q 30 40 60 0' stroke='#4A9BD8' stroke-width='7'/>
  <circle cx='150' cy='1840' r='22' stroke='#3FB6A8' stroke-width='7'/>
</g>
<g fill='#F26B5B' opacity='.45'><circle cx='1022' cy='142' r='9'/></g>
<g fill='#4A9BD8' opacity='.45'><circle cx='52' cy='1738' r='7'/></g>
""")

# ── 古风：宣纸 + 顶部淡墨 + 底部竹枝 ──────────────────────────────
_BG_GUFENG = svg("""
<rect width='1080' height='1920' fill='#F7F2E4'/>
<g fill='#2A2622' opacity='.055'>
  <ellipse cx='200' cy='20' rx='230' ry='88'/>
  <ellipse cx='920' cy='10' rx='200' ry='76'/>
  <ellipse cx='700' cy='1880' rx='300' ry='110'/>
</g>
<g stroke='#3A3630' stroke-width='3.5' fill='none' opacity='.20' stroke-linecap='round'>
  <path d='M0 1846 q 130 -34 236 -118'/>
  <path d='M74 1818 q 44 -46 30 -104'/>
  <path d='M150 1826 q 58 -22 82 -74'/>
  <path d='M236 1720 q 44 -8 74 -46'/>
</g>
<g fill='#3A3630' opacity='.16'>
  <ellipse cx='104' cy='1712' rx='16' ry='9' transform='rotate(-28 104 1712)'/>
  <ellipse cx='234' cy='1676' rx='15' ry='8' transform='rotate(-20 234 1676)'/>
</g>
<g stroke='#8A5A3E' stroke-width='4' opacity='.25' fill='none'>
  <path d='M900 1862 h120 M900 1882 h80'/>
</g>
""")


THEMES = {
    'papercraft': {
        'name': '剪纸 Papercraft',
        'dy': 'light',
        'bg': _BG_PAPER,
        'vars': {
            '--stem': '#1F7A5C', '--tag-bg': '#FFFFFFCC', '--tag-line': '#3FB6A8',
            '--tag-ink': '#1F7A5C', '--idx': '#8A7A63',
            '--opt-bg': '#F5A623', '--opt-line': '#E08E12', '--opt-ink': '#3A2A12',
            '--k-bg': '#FFFFFFE0', '--k-ink': '#B96E00',
            '--right-bg': '#F26B5B', '--right-line': '#D94A3A', '--right-ink': '#FFFFFF',
            '--right-k-bg': '#FFFFFF', '--right-k-ink': '#D94A3A',
            '--right-glow': 'rgba(242,107,91,.45)', '--expl': '#5B4B36', '--acc': '#D94A3A',
            '--motif': '#1F7A5C',
        },
        'extra': """
.opt,.pick{border-radius:28px;box-shadow:0 10px 0 #D98508,0 16px 26px rgba(120,80,20,.22)}
.q.reveal .opt.right,.q.reveal .pick.right{box-shadow:0 10px 0 #C43526,0 16px 30px rgba(200,60,40,.30)}
.q.reveal .opt{opacity:.62}
""",
    },
    'chalkboard': {
        'name': '黑板 Chalkboard',
        'dy': 'dark',
        'bg': _BG_CHALK,
        'vars': {
            '--font': KAI,
            '--stem': '#F4F1E4', '--tag-bg': '#FFFFFF18', '--tag-line': '#FFFFFF55',
            '--tag-ink': '#E8E2CE', '--idx': '#9DB3A6',
            '--opt-bg': 'transparent', '--opt-line': '#FFFFFF70', '--opt-ink': '#F1EDDD',
            '--k-bg': '#FFFFFF1A', '--k-ink': '#F1EDDD',
            '--right-bg': 'rgba(232,199,102,.20)', '--right-line': '#E8C766',
            '--right-ink': '#FFF6D8',
            '--right-k-bg': '#E8C766', '--right-k-ink': '#2A3A31',
            '--right-glow': 'rgba(232,199,102,.30)', '--expl': '#CFD8CC', '--acc': '#E8C766',
            '--motif': '#E8E2CE',
        },
        'extra': """
.opt,.pick{border-style:dashed;border-width:3px;border-radius:16px}
.q.reveal .opt.right,.q.reveal .pick.right{border-style:solid;border-width:4px}
.q.reveal .opt{opacity:.55}
""",
    },
    'swiss': {
        'name': '中式品牌 Swiss',
        'dy': 'light',
        'bg': _BG_SWISS,
        'vars': {
            '--stem': '#2A2520', '--tag-bg': '#FFFFFF', '--tag-line': '#B4432E',
            '--tag-ink': '#B4432E', '--idx': '#8A7B68',
            '--opt-bg': '#DFCDAD', '--opt-line': '#CFBB98', '--opt-ink': '#2A2520',
            '--k-bg': '#F6F2E9', '--k-ink': '#B4432E',
            '--right-bg': '#B4432E', '--right-line': '#9A3524', '--right-ink': '#FDF8EE',
            '--right-k-bg': '#FDF8EE', '--right-k-ink': '#B4432E',
            '--right-glow': 'rgba(180,67,46,.30)', '--expl': '#6A5C4C', '--acc': '#B4432E',
            '--motif': '#B4432E',
        },
        'extra': """
.opt,.pick{border-width:0;border-radius:14px}
.q.reveal .opt{opacity:.55}
.q.reveal .opt.right::after{color:#FDF8EE}
""",
    },
    'neumorph': {
        'name': '新拟态 Neumorph',
        'dy': 'light',
        'bg': _BG_NEU,
        'vars': {
            '--stem': '#1A1A1A', '--tag-bg': '#FFFFFF', '--tag-line': '#F3D9CF',
            '--tag-ink': '#8A6A5E', '--idx': '#A08D85',
            '--opt-bg': '#FFFFFF', '--opt-line': '#FFFFFF', '--opt-ink': '#1A1A1A',
            '--k-bg': '#FDF0EA', '--k-ink': '#D97757',
            '--right-bg': '#FFF0E9', '--right-line': '#E9A48C', '--right-ink': '#7A3A28',
            '--right-k-bg': '#E9A48C', '--right-k-ink': '#FFFFFF',
            '--right-glow': 'rgba(233,164,140,.40)', '--expl': '#6B5A52', '--acc': '#D97757',
            '--motif': '#D97757',
        },
        'extra': """
.opt,.pick{border-width:0;border-radius:26px;
  box-shadow:0 10px 28px rgba(214,168,152,.28),0 2px 6px rgba(214,168,152,.18)}
.q.reveal .opt.right,.q.reveal .pick.right{
  box-shadow:0 14px 34px rgba(233,164,140,.40),0 0 0 3px #E9A48C55}
.q.reveal .opt{opacity:.55}
""",
    },
    'nianhua': {
        'name': '年画剪纸 Nianhua',
        'dy': 'light',
        'bg': _BG_NIAN,
        'vars': {
            '--font': KAI,
            '--stem': '#8C1F1B', '--tag-bg': '#C8102E', '--tag-line': '#C8102E',
            '--tag-ink': '#FBF0DC', '--idx': '#A8705E',
            '--opt-bg': '#FBF0DC', '--opt-line': '#C8102E', '--opt-ink': '#7A2A1C',
            '--k-bg': '#C8102E', '--k-ink': '#FBF0DC',
            '--right-bg': '#C8102E', '--right-line': '#8C1F1B', '--right-ink': '#FFF3DC',
            '--right-k-bg': '#FBF0DC', '--right-k-ink': '#C8102E',
            '--right-glow': 'rgba(200,16,46,.35)', '--expl': '#7A4A32', '--acc': '#C8102E',
            '--motif': '#C8102E',
        },
        'extra': """
.opt,.pick{border-width:3px;border-radius:8px}
.q.reveal .opt{opacity:.55}
.q.reveal .opt.right::after{color:#FFF3DC}
""",
    },
    'doodle': {
        'name': '手绘涂鸦 Doodle',
        'dy': 'light',
        'bg': _BG_DOODLE,
        'vars': {
            '--font': KAI,
            '--stem': '#2B2B2B', '--tag-bg': '#FFFFFF', '--tag-line': '#2B2B2B',
            '--tag-ink': '#2B2B2B', '--idx': '#8A8378',
            '--opt-bg': '#FFFFFF', '--opt-line': '#2B2B2B', '--opt-ink': '#2B2B2B',
            '--k-bg': '#FBF0C4', '--k-ink': '#2B2B2B',
            '--right-bg': '#FCE96A', '--right-line': '#2B2B2B', '--right-ink': '#2B2B2B',
            '--right-k-bg': '#2B2B2B', '--right-k-ink': '#FCE96A',
            '--right-glow': 'rgba(252,233,106,.55)', '--expl': '#5C564C', '--acc': '#2B2B2B',
            '--motif': '#2B2B2B',
        },
        'extra': """
.opt{border-radius:26px 18px 30px 22px;transform:rotate(-.35deg)}
.opt:nth-child(2){border-radius:18px 30px 20px 26px;transform:rotate(.4deg)}
.opt:nth-child(3){border-radius:30px 22px 26px 18px;transform:rotate(-.25deg)}
.opt:nth-child(4){border-radius:20px 28px 18px 30px;transform:rotate(.3deg)}
.pick{border-radius:26px 20px 30px 22px}
.q.reveal .opt{opacity:.6}
.q.reveal .opt.right::after{color:#2B2B2B}
""",
    },
    'gufeng': {
        'name': '古风水墨 Guofeng',
        'dy': 'light',
        'bg': _BG_GUFENG,
        'vars': {
            '--font': KAI,
            '--stem': '#2A2622', '--tag-bg': '#FFFFFFCC', '--tag-line': '#C9B99A',
            '--tag-ink': '#8A5A3E', '--idx': '#9A8A72',
            '--opt-bg': '#FFFFFF', '--opt-line': '#EAE1CB', '--opt-ink': '#2A2622',
            '--k-bg': '#F5EDDA', '--k-ink': '#8A5A3E',
            '--right-bg': '#7A5740', '--right-line': '#6B4A32', '--right-ink': '#FBF6E8',
            '--right-k-bg': '#FBF6E8', '--right-k-ink': '#7A5740',
            '--right-glow': 'rgba(58,54,48,.22)', '--expl': '#6B6055', '--acc': '#8A5A3E',
            '--motif': '#8A5A3E',
        },
        'extra': """
.opt,.pick{border-width:2px;border-radius:20px;
  box-shadow:0 8px 22px rgba(120,100,70,.10)}
.q.reveal .opt{opacity:.55}
.q.reveal .opt.right::after{color:#FBF6E8}
""",
    },
    'ink': {
        'name': '墨黑森林 Ink',
        'dy': 'dark',
        'bg': ('radial-gradient(62% 38% at 88% 10%, rgba(53,197,224,.30) 0%, rgba(53,197,224,0) 66%),'
               'radial-gradient(70% 40% at 6% 94%, rgba(53,197,224,.10) 0%, rgba(53,197,224,0) 62%),'
               '#0E1C18'),
        'vars': {
            '--stem': '#EAF4F1', '--tag-bg': '#FFFFFF12', '--tag-line': '#FFFFFF1F',
            '--tag-ink': '#BFD6D0', '--idx': '#6E8A82',
            '--opt-bg': '#1B2C25', '--opt-line': '#22352C', '--opt-ink': '#DCE8E4',
            '--k-bg': '#1E3029', '--k-ink': '#7FD8E8',
            '--right-bg': '#0F3B44', '--right-line': '#35C5E0', '--right-ink': '#E8FEFF',
            '--right-k-bg': '#35C5E0', '--right-k-ink': '#062026',
            '--right-glow': 'rgba(53,197,224,.30)', '--expl': '#8FA8A0', '--acc': '#35C5E0',
            '--motif': '#35C5E0',
        },
        'extra': """
.opt,.pick{border-width:2px}
.q.reveal .opt{opacity:.55}
""",
    },
}

ORDER = ['papercraft', 'chalkboard', 'swiss', 'neumorph', 'nianhua', 'doodle', 'gufeng', 'ink']


def get(name):
    return THEMES.get(name) or THEMES['ink']


def var_block(name):
    t = get(name)
    return ';'.join('%s:%s' % (k, v) for k, v in t['vars'].items())


if __name__ == '__main__':
    for k in ORDER:
        print('%-11s %-18s %s' % (k, THEMES[k]['name'], THEMES[k].get('dy')))
