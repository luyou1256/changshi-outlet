# -*- coding: utf-8 -*-
"""把一期 20 题排成 41 帧画面（1 钩子 + 20×2）。"""
import os, json, io
import bg
import opening
import themes
import motifs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 当前主题名，main() 里设置，frame() 拿它给 <article> 加 theme-xxx 类。
# 用途：横版有个别主题的内框会压到内容（年画内框拉伸后在 92px，内容从 90px 起），
# 需要按主题单独让位，而 CSS 里只有类名能选到。
CUR_THEME = 'ink'
# 段位：名称 / 答对题数 / 颜色（越往上越"贵"）
RANKS = [
    ('黑铁', '0-2', '#6e6a63'),
    ('青铜', '3-5', '#b0724a'),
    ('白银', '6-8', '#b9c0c8'),
    ('黄金', '9-11', '#e8b954'),
    ('铂金', '12-14', '#8fd6d0'),
    ('钻石', '15-17', '#6fa8ff'),
    ('大师', '18-19', '#b47cf0'),
    ('王者', '20', '#ff5f52'),
]


def hud(total):
    """段位对照表：段位数量随题数缩放，5 题就 5 段，每段一个答对数档。"""
    n = min(len(RANKS), max(2, total))
    idxs = [round(i * (len(RANKS) - 1) / (n - 1)) for i in range(n)] if n > 1 else [len(RANKS) - 1]
    cells = []
    for i, ix in enumerate(idxs):
        lo = round(i * total / n)
        hi = total if i == n - 1 else max(lo, round((i + 1) * total / n) - 1)
        label = str(lo) if lo == hi else '%d-%d' % (lo, hi)
        name, _, color = RANKS[ix]
        cells.append('<div class="r"><b style="color:%s">%s</b><i>%s</i></div>'
                     % (color, name, label))
    return '<div class="hud">%s</div>' % ''.join(cells)


def stem_class(text, kind):
    n = len(text.replace('<b>', '').replace('</b>', ''))
    if kind == 'judge':
        return 's' if n <= 20 else ('m' if n <= 30 else 'l')
    return 's' if n <= 24 else ('m' if n <= 34 else 'l')


def hook_frame(total=20, land=False):
    """开场只有一句话：随机挑的开头语，配段位表。
    原来还有一行「20 道题，答完对段位」，太啰嗦，去掉了。"""
    # 首图不显示「本期是」三个字；配音仍念整句，两边只差这个前缀
    ls = opening.cover_lines()
    # 字号按最长那一行算：一行的句子可以撑到 111，两行的按长的那行缩，
    # 下限 72，上限 128（再大就顶到安全区边上了）
    longest = max(1, max(len(x) for x in ls))
    # 实测：这字体一个汉字占 1.01 个字号。正文区现在是 750px（右边留给抖音按钮），
    # 按 748 反推：7 字 106px、8 字 93px，再大会自动折行、把第二行甩出来
    size = min(118, max(70, int(748 / longest)))
    body = '<br>'.join(ls)
    # 专题期把左上角换成专题名，题数挪到右边——封面一眼能看出这期讲什么
    topic = (os.environ.get('TOPIC') or '').strip()
    left = ('%s专场' % topic) if topic else ('本期 %d 题' % total)
    right = ('本期 %d 题' % total) if topic else '常识快问'
    return ('<article class="q hook%s theme-%s">'
            '<div class="top"><span class="tag">%s</span>'
            '<span class="idx">%s</span></div>'
            '%s<div class="hookmid">'
            '<div class="hl1" style="font-size:%dpx">%s</div>'
            '</div>'
            '</article>') % (' land' if land else '', CUR_THEME,
                             left, right, motif_html(), size, body)


DYN = ('秦', '汉', '唐', '宋', '元', '明', '清', '周', '商', '夏')


# 主题 -> 用哪几个图形。顺序就是摆放顺序：前两个在顶部，其余在底部。
BY_TOPIC = [
    # 历史 / 朝代 / 人物
    (('秦', '汉', '周', '商', '夏', '春秋', '战国'),
     ['ding', 'bamboo', 'coin', 'wall', 'scroll', 'seal', 'crown', 'sword']),
    (('唐',), ['vase', 'fan', 'bell', 'scroll', 'seal', 'brush', 'pipa', 'teapot']),
    (('宋',), ['vase', 'book', 'scroll', 'seal', 'fan', 'guqin', 'teapot', 'coin']),
    (('元', '明', '清'), ['vase', 'fan', 'seal', 'wall', 'lantern', 'teapot', 'scroll', 'crown']),
    (('历史', '人物', '文化', '古文', '文学', '成语', '神话'),
     ['scroll', 'seal', 'brush', 'book', 'ding', 'sword', 'crown', 'lantern']),
    # 诗词 / 音乐 / 影视
    (('诗', '词'), ['brush', 'poem', 'inkstone', 'scroll', 'fan', 'brushstand', 'book', 'seal']),
    (('音乐', '歌曲', '乐器'), ['note', 'guqin', 'pipa', 'drum', 'piano', 'mic', 'bell', 'film']),
    (('影视', '电影', '电视'), ['film', 'camera', 'screen', 'mic', 'note', 'kite', 'book', 'star']),
    # 地理 / 国情
    (('地理', '世界', '国情', '旅游', '地图'),
     ['mount', 'globe', 'map', 'compass', 'river', 'island', 'bridge', 'sun']),
    (('天气', '气候', '自然'), ['cloud', 'sun', 'snow', 'river', 'volcano', 'tree', 'mount', 'star']),
    # 科学 / 物理 / 化学 / 生物
    (('物理',), ['magnet', 'bulb', 'battery', 'gear', 'lens', 'thermo', 'atom', 'telescope']),
    (('化学',), ['flask', 'tube', 'atom', 'thermo', 'bulb', 'battery', 'lens', 'gear']),
    (('生物', '植物', '动物'), ['cell', 'dna', 'leaf', 'tree', 'micro', 'lens', 'flask', 'tube']),
    (('科学', '科技', '天文', '百科'),
     ['atom', 'rocket', 'satellite', 'chip', 'bulb', 'gear', 'telescope', 'dna']),
    (('数学',), ['ruler', 'triangle', 'compasses', 'balance', 'abacus', 'chip', 'clock', 'gear']),
    (('电脑', '网络', '互联网'), ['screen', 'chip', 'satellite', 'gear', 'bulb', 'battery', 'atom', 'rocket']),
    # 科目一 / 交通
    (('科目一', '交通', '驾驶', '汽车', '道路'),
     ['light', 'zebra', 'wheel', 'speed', 'parking', 'gas', 'car', 'warn']),
    # 法律 / 经济
    (('法律', '法规'), ['gavel', 'doc', 'seal', 'balance', 'bank', 'book', 'scroll', 'key']),
    (('经济', '金融', '货币'), ['money', 'bank', 'coin', 'cart', 'doc', 'gavel', 'shop', 'key']),
    # 生活 / 体育
    (('生活', '常识'), ['house', 'cup', 'key', 'clock', 'cart', 'pill', 'mailbox', 'money']),
    (('体育', '运动'), ['ball', 'helmet', 'bike', 'walk', 'clock', 'star', 'cup', 'kite']),
]
# 匹配不上任何分类的（多半是人名，如「李白」「苏轼」），按人物摆
DEFAULT_MOTIFS = ['scroll', 'seal', 'brush', 'book', 'crown', 'sword', 'fan', 'lantern']


def motif_keys(topic=''):
    """凑够 8 个：前 3 个放标题上面，后 5 个放进度条下面。"""
    t = (topic or '').strip()
    pool = DEFAULT_MOTIFS
    if t:
        for words, keys in BY_TOPIC:
            if any(w in t for w in words):
                pool = keys
                break
    out = []
    i = 0
    while len(out) < 8:
        out.append(pool[i % len(pool)])
        i += 1
    return out


def motif_char(topic=''):
    """从本期主题取一个装饰用的字。

    有朝代就用朝代（秦始皇 → 秦），没有就取头一个字（李白 → 李）。
    一个字的辨识度比模糊的简笔画高得多，而且渲染永远不会失败。
    """
    t = (topic or '').strip()
    if not t:
        return ''
    for d in DYN:
        if d in t:
            return d
    return t[0]


def motif_html():
    """顶部两个、底部三个小图形。

    只放在 y<170 和 y>1550 这两条空带里——中间是题干和选项，
    任何图形压上去都会影响读字（460px 的大字试过，压得一塌糊涂）。
    """
    if os.environ.get('MOTIF') == '0':
        return ''
    keys = motif_keys(os.environ.get('TOPIC') or '')
    if not keys:
        return ''
    top = ''.join(motifs.icon(k, 104) for k in keys[0:3])
    bot = ''.join(motifs.icon(k, 72) for k in keys[3:8])
    # 倒计时进度条：静态帧只画轨道，填充由 make_video 按秒推进；
    # 预览图用 CD_W 塞一个中间值，不然看不出来
    pct = os.environ.get('CD_W', '0')
    bar = '<div class="cd"><i style="width:%s%%"></i></div>' % pct
    return ('<div class="mol top">%s</div>'
            '%s<div class="mol bot">%s</div>') % (top, bar, bot)


def _opt_text(o):
    """选项可能存成 {'k':'A','v':'文本'}，也可能就是字符串。
    历史快照里是前者，pick.py 产出的是后者，两种都得认。"""
    return (o.get('v') or '') if isinstance(o, dict) else str(o)


def frame(q, reveal, total=20, land=False):
    is_judge = q['t'] == 'judge'
    cls = ' type-judge' if is_judge else ''
    vals = [_opt_text(o) for o in q['opts']]
    if is_judge:
        body = '<div class="picks">%s</div>' % ''.join(
            '<div class="pick%s"><span class="k">%s</span><span class="v">%s</span></div>'
            % (' right' if reveal and k == q['ans'] else '', k, v)
            for k, v in zip('AB', vals))
    else:
        # 横版：选项里最长的超过 7 个字就改成一列四排（2×2 会把长选项挤成
        # 两行，卡片高度不齐）。竖版不受影响，始终竖排。
        onecol = land and max((len(v) for v in vals), default=0) > 7
        body = '<div class="opts%s">%s</div>' % (
            ' c1' if onecol else '',
            ''.join('<div class="opt%s"><span class="k">%s</span>'
                    '<span class="v">%s</span></div>'
                    % (' right' if reveal and k == q['ans'] else '', k, v)
                    for k, v in zip('ABCD', vals)))

    foot = ('<div class="expl">%s</div>' % q['expl'] if reveal else '<div class="expl"></div>')

    return ('<article class="q%s%s%s theme-%s">'
            '<div class="top"><span class="idx">第 %s 题</span></div>'
            '%s<div class="stem %s"><span>%s</span></div>'
            '%s<div class="foot">%s</div></article>'
            ) % (' reveal' if reveal else '', cls, ' land' if land else '',
                 CUR_THEME,
                 q['no'], motif_html(),
                 stem_class(q['stem'], q['t']), q['stem'], body, foot)


CSS = """
:root{--bg:#0b0d10;--card:#14181d;--ink:#f4f5f7;--ink-2:#9aa3ad;--ink-3:#666e78;
--hot:#f07b3f;--ok:#3ecf8e;--gold:#e8b954;
--sans:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
__VARS__}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#000;font-family:var(--sans);-webkit-font-smoothing:antialiased;
display:flex;flex-direction:column;align-items:center}
/* 竖屏铺满时左右会被裁掉一截：1080×1920 塞进 1080×2400 要放大 1.25 倍，
   左右各切掉 135px。所以右边距不能只在视频坐标里算——188px 算着安全，
   到手机上只剩约 100px，正好压住点赞那排按钮。
   240px 在最宽的机型（19.5:9）上也还有 170 左右，碰不到。 */
.q{width:1080px;height:1920px;flex:0 0 auto;background:__BG__;
padding:180px 240px 420px 90px;display:flex;flex-direction:column;
justify-content:space-between;position:relative;overflow:hidden}
.q>*{position:relative}
.top{display:flex;justify-content:space-between;align-items:center;flex:0 0 auto}
/* 题目帧顶栏只剩题号，靠左对齐；封面帧还有左右两个标签，保持两端 */
.q:not(.hook) .top{justify-content:flex-start}
.tag{font-size:30px;letter-spacing:.14em;color:var(--tag-ink);background:var(--tag-bg);
border:1px solid var(--tag-line);border-radius:999px;padding:12px 28px}
.idx{font-size:34px;letter-spacing:.1em;color:var(--idx);font-variant-numeric:tabular-nums}
/* 右上角常驻引导（2026-12-01）。挂在 .q 的伪元素上，所有帧自动都有：
   开场、题面、答案、结尾一视同仁，而且位置写死在这儿，
   题面帧切答案帧时不会跳。
   颜色不用 var(--acc)：八个主题的强调色差太远（水墨是青、涂鸦 #2B2B2B 几乎是黑的），
   放到涂鸦主题上等于隐形。
   也不能用「深底金字」：实测八个主题里六个是浅色背景（剪纸/瑞士/新拟态/年画/
   涂鸦/古风），深灰胶囊压在米白底上发脏，金字又发暗，一眼看不出。
   所以改成实心金底 + 深褐字，自带高亮，深浅背景上都抢眼，对比度约 9:1。
   位置在 padding-top(180px) 上方，不压题干；右边对齐内容右边界（240px），
   竖屏放大 1.25 倍左右各裁 135px 之后仍离裁切线 100 多 px。 */
.q::after{content:'每日一期 · 关注不迷路';
/* top 必须卡在「主题图形底边(约 125)」和「顶栏 .top 顶边(180)」之间，
   118 会压住右上角那个图形（实测开场帧的笔被盖住一半），130 刚好躲开。 */
position:absolute;top:138px;right:240px;
font-size:24px;letter-spacing:.06em;line-height:1;
color:#FFFFFF;background:rgba(18,18,18,.82);
border:1px solid rgba(232,185,84,.9);border-radius:999px;
padding:7px 18px;white-space:nowrap;pointer-events:none}
/* 几何账（实测）：主题图形底边 136、顶栏顶边 180，中间只有 44px。
   角标 24px 字 + 上下 padding 7 + 边框 2 = 40，卡在 138~178，上下各留 2px。
   再大就会压图形或题号。 */
.stem{display:flex;flex-direction:column;justify-content:flex-end;
font-weight:500;line-height:1.42;color:var(--stem);font-family:var(--font,inherit)}
.stem span{display:block;width:100%;text-wrap:pretty}
.stem b{color:var(--acc);font-weight:600}
.stem{flex:0 0 auto}
.stem.s{font-size:72px;min-height:160px}
.stem.m{font-size:62px;min-height:180px}
.stem.l{font-size:52px;min-height:200px}
.type-judge .stem.s{font-size:84px;min-height:300px}
.type-judge .stem.m{font-size:68px;min-height:300px}
.type-judge .stem.l{font-size:58px;min-height:300px}
/* 选项区高度固定（4×176 + 3×28 = 788），不跟着解析的字数变——
   解析只出现在答案帧，要是让选项区去吸收剩余空间，题面帧和答案帧的框高会不一样，
   切换那一下整排框会跳。 */
.opts{display:flex;flex-direction:column;gap:26px;flex:0 0 auto}
/* 边框统一 3px：答案帧正确项要是改 border-width，那一个框会比别的框高 2px，
   整排跟着挪，题面帧和答案帧就对不上了。 */
.opt{position:relative;display:flex;align-items:center;gap:30px;background:var(--opt-bg);
border:3px solid var(--opt-line);border-radius:24px;padding:40px 34px;min-height:200px;flex:0 0 auto}
.opt .k{flex:0 0 auto;width:72px;height:72px;border-radius:18px;background:var(--k-bg);
color:var(--k-ink);font-size:38px;font-weight:600;display:flex;align-items:center;justify-content:center}
.opt .v{font-size:54px;line-height:1.28;color:var(--opt-ink);font-family:var(--font,inherit)}
/* 揭晓答案不再把正确项撑大：题面帧和答案帧的排布一模一样，切换时不跳。
   突出靠描边、外发光、轻微放大（transform 不占位）和一个对勾。 */
.q.reveal .opt{opacity:.38}
.q.reveal .opt.right{opacity:1;background:var(--right-bg);border-color:var(--right-line);
border-width:3px;box-shadow:0 0 0 6px var(--right-glow),0 0 60px var(--right-glow);
transform:scale(1.02)}
.q.reveal .opt.right .k{background:var(--right-k-bg);color:var(--right-k-ink)}
.q.reveal .opt.right .v{color:var(--right-ink);font-weight:600}
.q.reveal .opt.right::after{content:'✓';position:absolute;right:36px;top:50%;
transform:translateY(-50%);font-size:46px;font-weight:700;color:var(--acc)}
/* 判断题只有两个选项，框撑满一屏会瘦成长条（773×359，看着像两扇门）。
   限高 600，剩下的空间交给上下间隙。 */
.picks{display:flex;gap:32px;flex:1 1 auto;min-height:400px;max-height:600px}
.pick{flex:1 1 0;min-height:400px;border-radius:30px;background:var(--opt-bg);
border:3px solid var(--opt-line);position:relative;display:flex;
align-items:center;justify-content:center}
.pick .k{position:absolute;left:34px;top:30px;font-size:36px;font-weight:600;color:var(--idx)}
.pick .v{font-size:116px;font-weight:600;color:var(--opt-ink);letter-spacing:.08em;font-family:var(--font,inherit)}
.q.reveal .pick{opacity:.38}
.q.reveal .pick.right{opacity:1;background:var(--right-bg);border-color:var(--right-line);
border-width:3px;box-shadow:0 0 0 6px var(--right-glow),0 0 60px var(--right-glow)}
.q.reveal .pick.right::after{content:'✓';position:absolute;right:28px;top:24px;
font-size:46px;font-weight:700;color:var(--acc)}
.q.reveal .pick.right .k{color:var(--acc)}
.q.reveal .pick.right .v{color:var(--right-ink)}
/* 解析区高度也钉死：题面帧那里是空的，但必须占同样的位置，
   否则两帧的剩余空间不一样，选项区上下会挪 */
.foot{flex:0 0 auto;min-height:96px}
.meter{display:flex;align-items:center;gap:20px}
.meter .label{font-size:26px;letter-spacing:.2em;color:var(--ink-3)}
.dots{display:flex;gap:12px}
.dots i{width:16px;height:16px;border-radius:50%;background:var(--hot);display:block}
.prog{margin-left:auto;font-size:26px;letter-spacing:.1em;color:var(--ink-3);
font-variant-numeric:tabular-nums}
.expl{font-size:35px;line-height:1.42;color:var(--expl);font-family:var(--font,inherit)}
.expl b{color:var(--acc);font-weight:600}
.hud{flex:0 0 auto;display:flex;border-top:1px solid #ffffff12;padding-top:18px}
.hud .r{flex:1;display:flex;flex-direction:column;align-items:center;gap:7px}
.hud .r b{font-size:23px;font-weight:600;letter-spacing:.04em}
.hud .r i{font-size:18px;font-style:normal;color:#565d66;font-variant-numeric:tabular-nums}
.hook .hookmid{display:flex;flex-direction:column;justify-content:center;flex:1 1 auto}
.hook .hl1{font-size:110px;line-height:1.24;font-weight:600;color:var(--stem);letter-spacing:.01em}
.hook .hl2{margin-top:38px;font-size:42px;line-height:1.5;color:var(--acc);letter-spacing:.02em}
/* 主题小图形：上面 3 个（标题上方），下面 5 个（进度条下方）。
   宽度跟题干、选项对齐（750px），两端撑满；颜色压到 .24，看得见但不抢眼。 */
.mol{position:absolute;left:90px;width:750px;display:flex;align-items:center;
justify-content:space-between;color:var(--motif,var(--acc));
pointer-events:none;line-height:0;opacity:.24}
.mol.top{top:32px}
.mol.bot{bottom:288px}
.mol .mo{display:block}
/* 倒计时进度条：解析下面 12px，宽 750 与选项对齐，高 6px 圆头 */
.cd{position:absolute;left:90px;bottom:404px;width:750px;height:6px;border-radius:3px;
background:color-mix(in srgb,var(--motif,var(--acc)) 18%,transparent);overflow:hidden}
.cd i{display:block;height:100%;width:0;border-radius:3px;
background:var(--motif,var(--acc))}

/* ── 横版 16:9（2026-12-09 加）─────────────────────────
   竖版是纵向堆叠（题干→选项→解析），横版宽度够，改成左右分栏：
   左列题干 + 解析，右列四个选项。高度只有 1080，字号整体收一档。
   图形和进度条的位置是按竖版坐标写死的，横版直接关掉——
   .mol 是纯装饰，.cd 是竖版的进度条（横版用 make_video 的 drawbox 那条）。 */
/* 布局按用户给的参考图（2026-12-09）：题干居中两行大字，
   选项 2×2 网格居中，右边留出抖音点赞/收藏那排按钮的位置。
   参考图右侧按钮约占 15%，这里 padding-right 给到 340px（1920 的 17.7%）。 */
.q.land{width:1920px;height:1080px;padding:112px 340px 40px 90px;
display:flex;flex-direction:column;justify-content:flex-start;align-items:center;
text-align:center;overflow:hidden;
/* 主题背景都是按 1080×1920 画的 SVG（年画、黑板的边框尤其明显）。
   横版 1920×1080 不约束尺寸的话会平铺重复，红色边框会竖着出现好几道。
   拉伸填满：只有一圈，代价是边框线粗细略不均。 */
background-size:100% 100%;background-repeat:no-repeat}
.q.land .top{position:absolute;top:52px;left:90px}
.q.land .stem{justify-content:center;align-items:center;text-align:center;
min-height:0;max-width:100%;padding-top:0}
.q.land .stem span{text-align:center}
.q.land .stem.s{font-size:96px;min-height:0;line-height:1.28}
.q.land .stem.m{font-size:84px;min-height:0;line-height:1.3}
.q.land .stem.l{font-size:72px;min-height:0;line-height:1.34}
.q.land .type-judge .stem.s,.q.land .type-judge .stem.m,
.q.land .type-judge .stem.l{font-size:78px;min-height:0}
/* 四个选项 2×2，不是竖排——参考图就是这个形状。
   行间距给到 44，题干到选项给到 84，压掉四周的空白。 */
.q.land .opts{display:grid;grid-template-columns:1fr 1fr;gap:52px 40px;
width:100%;margin-top:150px;flex:0 0 auto}
.q.land .opt{min-height:0;padding:38px 30px;gap:26px;justify-content:flex-start;
text-align:left}
.q.land .opt .k{width:64px;height:64px;font-size:34px}
.q.land .opt .v{font-size:60px}
.q.land .opt.right::after{right:26px}
/* 选项文字长（超过 8 字）时改成一列四排：2×2 会把长选项挤成两行，
   卡片高度不一，整块歪掉。四排每条单行，反而整齐。
   判断在 frame() 里做，命中就给 .opts 加 c1 类。 */
.q.land .opts.c1{grid-template-columns:1fr;gap:22px}
.q.land .opts.c1 .opt{padding:18px 30px}
.q.land .opts.c1 .opt .v{font-size:52px}
.q.land .picks{width:100%;max-height:none;min-height:0;margin-top:84px;
gap:40px;flex:0 0 auto;height:300px}
.q.land .pick{min-height:0}
.q.land .pick .v{font-size:110px}
/* 解析在题干和选项下面居中，字号收一档，别抢题干 */
.q.land .foot{min-height:0;margin-top:40px;flex:0 0 auto;max-width:100%}
.q.land .expl{font-size:38px;line-height:1.5;text-align:center}
/* 角标挪到内容右边界，不压抖音按钮区 */
.q.land::after{top:52px;right:340px}
/* 年画的内框拉伸后落在 92px，而内容默认从 90px 起，正好压线。
   单独给它让出位置：左边距 90→150，标题跟着右移一点，但整块还在画面中间。 */
.q.land.theme-nianhua{padding-left:150px;padding-right:340px}
.q.land.theme-nianhua::after{right:340px}
/* 封面帧横版：一行大字居中 */
.q.land.hook{display:flex;flex-direction:column;justify-content:center;
padding:80px 340px 80px 90px}
.q.land.hook .hookmid{flex:0 0 auto}
.q.land.hook .hl1{font-size:96px;text-align:center}
.q.land .mol,.q.land .cd{display:none}
/* 右上角常驻引导：横版不裁边，直接贴右上 */
.q.land::after{top:88px;right:120px}
/* 封面帧横版：一行大字居中 */
.q.land.hook{display:flex;flex-direction:column;justify-content:center;
padding:80px 140px}
.q.land.hook .hookmid{flex:0 0 auto}
.q.land.hook .hl1{font-size:96px;text-align:center}
__EXTRA__
"""


def main():
    items = json.load(io.open(os.path.join(HERE, 'episode.json'), encoding='utf-8'))
    n = len(items)
    conf = bg.load()
    # THEME 环境变量优先；没给就跟着 bg.json 的 style 走，认不出就退回墨黑
    theme = (os.environ.get('THEME') or '').strip()
    if not theme:
        st = conf.get('style') or 'ink'
        theme = st if st in themes.THEMES else 'ink'
    th = themes.get(theme)
    global CUR_THEME
    CUR_THEME = theme   # frame() 拿它给 article 加 theme-xxx 类
    # 片头（封面首图那帧）默认不做：用户 2026-12-08 定的，网页上可以单独开关。
    # 不做片头时第一帧直接是第 1 题的题干，帧数从 1+2n 变成 2n。
    # 默认就不做片头（2026-12-08 用户定的）。服务端想加回来才传 NO_INTRO=0。
    # 这里用默认值兜底，是因为服务进程可能是旧代码、根本不会传这个变量。
    no_intro = os.environ.get('NO_INTRO', '1') == '1'
    # 版式：竖版 1080×1920（默认），横版 1920×1080。网页上选「横版」才传 land。
    land = (os.environ.get('ORIENT') or '').strip() == 'land'
    frames = [] if no_intro else [hook_frame(n, land)]
    for q in items:
        frames.append(frame(q, False, n, land))
        frames.append(frame(q, True, n, land))
    bgval = bg.css(conf) if (theme not in themes.THEMES and conf.get('style') == 'custom') \
        else th['bg']
    # 横版：主题背景是按 1080×1920 画的 SVG，默认 preserveAspectRatio 会保持比例
    # 居中，1920×1080 的画布两侧就露出黑底。强制 none 让它拉伸铺满——
    # 边框线会略变形，但只有一圈，不会平铺重复，也不会露黑边。
    if land and '%3Csvg' in bgval:
        bgval = bgval.replace('%3Csvg', '%3Csvg%20preserveAspectRatio%3D%27none%27', 1)
    css = (CSS.replace('__VARS__', themes.var_block(theme))
              .replace('__BG__', bgval)
              .replace('__EXTRA__', th['extra']))
    html = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<title>本期画面</title><style>%s</style></head><body>%s</body></html>'
            % (css, ''.join(frames)))
    out = os.path.join(ROOT, 'video-frames.html')
    io.open(out, 'w', encoding='utf-8').write(html)
    print('生成', out, '帧数', len(frames), '风格', theme, th['name'])


if __name__ == '__main__':
    main()
