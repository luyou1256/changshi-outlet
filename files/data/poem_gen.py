# -*- coding: utf-8 -*-
"""唐诗宋词题：上句选下句 / 作者是谁 / 唐还是宋。

两道筛，缺一不可：
1. 只在《唐诗三百首》《宋词三百首》里找 —— 选本本身就是"哪首值得读"的答案
2. 诗里必须含**名句**（下面这张表）—— 三百首里也有《筹笔驿》这种没人读的，
   光靠选本不够。不筛名句，出来的题问答两端都不知道在说什么。
"""
import io
import os
import re
import json
import random
import collections
import opencc

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.join(HERE, 'ext', 'poem')
OUT = os.path.join(HERE, 'poem-unified.json')

_T2S = opencc.OpenCC('t2s')
PUNCT = '，。？！；：、'

# opencc 只转繁简，这些是古籍里的异体/通假写法，不转观众会当成错别字
VAR_CHAR = str.maketrans({
    '衮': '滚', '劒': '剑', '桮': '杯', '迳': '径', '沈': '沉', '衹': '只',
    '疎': '疏', '飜': '翻', '隣': '邻', '廻': '回', '牕': '窗', '舘': '馆',
    '粧': '妆', '翫': '玩', '讐': '仇', '閒': '闲', '蔕': '蒂', '鴈': '雁',
    '鴎': '鸥', '麤': '粗', '盃': '杯', '註': '注', '鍊': '炼', '牀': '床',
    '鎻': '锁', '鬪': '斗', '鬭': '斗', '睠': '眷', '屓': '赑', '綉': '绣',
    '鏁': '锁', '箒': '帚', '麪': '面', '棃': '梨', '秊': '年', '喫': '吃',
    '擡': '抬', '煑': '煮', '氷': '冰', '呌': '叫', '冩': '写', '畱': '留',
    '囘': '回', '煖': '暖', '龢': '和', '疉': '叠', '倂': '并', '刦': '劫',
    '猨': '猿', '谿': '溪', '隂': '阴',
})

# 名句片段（不含标点，匹配时不看标点）。不求全，只求真——宁可少，不要出没听过的。
FAMOUS = """
床前明月光 举头望明月 疑是地上霜 春眠不觉晓 处处闻啼鸟 夜来风雨声
白日依山尽 欲穷千里目 更上一层楼 千山鸟飞绝 万径人踪灭 孤舟蓑笠翁
锄禾日当午 谁知盘中餐 粒粒皆辛苦 慈母手中线 游子身上衣 谁言寸草心
两个黄鹂鸣翠柳 一行白鹭上青天 窗含西岭千秋雪 无边落木萧萧下 不尽长江滚滚来
会当凌绝顶 一览众山小 国破山河在 城春草木深 感时花溅泪 恨别鸟惊心
出师未捷身先死 长使英雄泪满襟 烽火连三月 家书抵万金 露从今夜白 月是故乡明
黄鹤一去不复返 白云千载空悠悠 晴川历历汉阳树 芳草萋萋鹦鹉洲
海内存知己 天涯若比邻 黄河远上白云间 一片孤城万仞山 春风不度玉门关
劝君更尽一杯酒 西出阳关无故人 秦时明月汉时关 但使龙城飞将在
葡萄美酒夜光杯 欲饮琵琶马上催 醉卧沙场君莫笑 古来征战几人回
独在异乡为异客 每逢佳节倍思亲 遥知兄弟登高处 遍插茱萸少一人
桃花潭水深千尺 不及汪伦送我情 两岸猿声啼不住 轻舟已过万重山
飞流直下三千尺 疑是银河落九天 天生我材必有用 千金散尽还复来
长风破浪会有时 直挂云帆济沧海 抽刀断水水更流 举杯消愁愁更愁
举杯邀明月 对影成三人 安能摧眉折腰事权贵 使我不得开心颜
月落乌啼霜满天 江枫渔火对愁眠 姑苏城外寒山寺 夜半钟声到客船
曾经沧海难为水 除却巫山不是云 春蚕到死丝方尽 蜡炬成灰泪始干
相见时难别亦难 东风无力百花残 心有灵犀一点通 此情可待成追忆
身无彩凤双飞翼 停车坐爱枫林晚 霜叶红于二月花 何当共剪西窗烛
清明时节雨纷纷 路上行人欲断魂 借问酒家何处有 牧童遥指杏花村
松下问童子 言师采药去 只在此山中 云深不知处
千呼万唤始出来 犹抱琵琶半遮面 同是天涯沦落人 相逢何必曾相识
在天愿作比翼鸟 在地愿为连理枝 天长地久有时尽 此恨绵绵无绝期
野火烧不尽 春风吹又生 春潮带雨晚来急 野渡无人舟自横
旧时王谢堂前燕 飞入寻常百姓家 沉舟侧畔千帆过 病树前头万木春
东边日出西边雨 道是无晴却有晴 商女不知亡国恨 隔江犹唱后庭花
千里莺啼绿映红 水村山郭酒旗风 大漠孤烟直 长河落日圆
劝君莫惜金缕衣 花开堪折直须折 人面不知何处去 桃花依旧笑春风
少小离家老大回 乡音无改鬓毛衰 莫愁前路无知己 天下谁人不识君
海上生明月 天涯共此时 空山新雨后 明月松间照 清泉石上流
独怜幽草涧边生 黄沙百战穿金甲 不破楼兰终不还 洛阳亲友如相问
一片冰心在玉壶 忽如一夜春风来 千树万树梨花开 前不见古人 后不见来者
念天地之悠悠 独怆然而涕下 大鹏一日同风起 扶摇直上九万里
欲将轻骑逐 大雪满弓刀 洛阳城里见秋风 欲作家书意万重
十里一走马 五里一扬鞭 五月天山雪 无花只有寒
但愿人长久 千里共婵娟 明月几时有 把酒问青天 大江东去 浪淘尽
十年生死两茫茫 不思量 自难忘 寻寻觅觅 冷冷清清 凄凄惨惨戚戚
花自飘零水自流 一种相思 两处闲愁 众里寻他千百度 蓦然回首
那人却在 灯火阑珊处 醉里挑灯看剑 梦回吹角连营 了却君王天下事
三十功名尘与土 八千里路云和月 莫等闲 白了少年头 空悲切
无可奈何花落去 似曾相识燕归来 衣带渐宽终不悔 为伊消得人憔悴
昨夜西风凋碧树 独上高楼 望尽天涯路 落花人独立 微雨燕双飞
无情不似多情苦 一寸还成千万缕 天涯地角有穷时 只有相思无尽处
今宵酒醒何处 杨柳岸 晓风残月 多情自古伤离别 更那堪 冷落清秋节
此情无计可消除 才下眉头 却上心头 云中谁寄锦书来 雁字回时
""".split()

FAMOUS = [f for f in FAMOUS if len(f) >= 4]


# 乐府分类前缀，不是真正的篇名
YUE_PREFIX = ('鼓吹曲辞', '横吹曲辞', '杂曲歌辞', '相和歌辞', '琴曲歌辞',
              '郊庙歌辞', '近代曲辞', '新乐府辞')


def clean_title(t):
    t = t or ''
    for p in YUE_PREFIX:
        if t.startswith(p):
            t = t[len(p):].strip()
    t = re.sub(r'\s*[一二三四五六七八九十]+$', '', t)          # 「出塞 一」「其二」
    t = re.sub(r'\s+', ' ', t).strip(' 《》')
    return t


# 数据里明确标错/标歪的，按名句强制纠正。键是名句，值是(作者, 篇名)
TITLE_FIX = {
    '白日依山尽': ('王之涣', '登鹳雀楼'),    # 数据标成朱斌《登楼》
    '少小离家老大回': ('贺知章', '回乡偶书'),  # 数据标成黄拱《还乡偶书》
    '劝君更尽一杯酒': ('王维', '送元二使安西'),  # 数据用的是别名《渭城曲》
    '秦时明月汉时关': ('王昌龄', '出塞'),
    '葡萄美酒夜光杯': ('王翰', '凉州词'),
    '松下问童子': ('贾岛', '寻隐者不遇'),      # 数据另有孙革《访羊尊师》同名诗
    '欲将轻骑逐': ('卢纶', '和张仆射塞下曲'),
    '千呼万唤始出来': ('白居易', '琵琶行'),     # 数据作《琵琶引》
    '黄河远上白云间': ('王之涣', '凉州词'),
    '一片孤城万仞山': ('王之涣', '凉州词'),
    '春风不度玉门关': ('王之涣', '凉州词'),
    '洛阳亲友如相问': ('王昌龄', '芙蓉楼送辛渐'),  # 数据带「二首」
    '海内存知己': ('王勃', '送杜少府之任蜀州'),
    '旧时王谢堂前燕': ('刘禹锡', '乌衣巷'),
    '长风破浪会有时': ('李白', '行路难'),
    # 千问核对出来的两处
    '劝君莫惜金缕衣': ('杜秋娘', '金缕衣'),
    '十年生死两茫茫': ('苏轼', '江城子'),
}

# 数据库里的字词讹误（不是异体字，是抄错了），照原文印出来观众会当错别字
TEXT_FIX = {
    '江枫渔父对愁眠': '江枫渔火对愁眠',
    '床前看月光': '床前明月光',      # 古本作「看月光」，通行本作「明月光」
    '乡音难改鬓毛衰': '乡音无改鬓毛衰',
    # 以下是让模型把 54 联逐句核过之后发现的
    '黄砂直上白云间': '黄河远上白云间',
    '忽然一夜春风来': '忽如一夜春风来',
    '两岸猨声啼不尽': '两岸猿声啼不住',
    '两岸猿声啼不尽': '两岸猿声啼不住',   # 「不尽」通行本作「不住」
}


def t2s(s):
    return _T2S.convert(s or '').translate(VAR_CHAR)


def clean(s):
    s = t2s(s).strip()
    s = re.sub(r'^[（(].*?[)）]', '', s).strip()
    s = re.sub(r'^[其一二三四五六七八九十]+[、.．]', '', s).strip()
    return s


def split_lines(paragraphs):
    out = []
    for p in paragraphs:
        p = clean(p)
        if not p:
            continue
        for seg in re.findall(r'[^，。？！；：、]+[，。？！；：、]?', p):
            seg = seg.strip()
            for bad, good in TEXT_FIX.items():
                if bad in seg:
                    seg = seg.replace(bad, good)
            if 4 <= len(seg.rstrip(PUNCT)) <= 14:
                out.append(seg)
    return out


def bare(s):
    return s.rstrip(PUNCT)


def norm_text(s):
    return re.sub(r'[，。？！；：、\s]', '', s)


def load_poems():
    items = []
    for fn, kind, name_key in (('tang300.json', '唐', 'title'),
                               ('song300.json', '宋', 'rhythmic')):
        for x in json.load(io.open(os.path.join(EXT, fn), encoding='utf-8')):
            lines = split_lines(x.get('paragraphs') or [])
            if len(lines) < 2:
                continue
            items.append(dict(kind=kind, title=clean_title(clean(x.get(name_key) or '')),
                              author=clean(x.get('author') or ''), lines=lines))

    for x in items:
        if len(x['author']) > 5 or x['author'] in ('无名氏', '佚名', '不详'):
            x['author'] = ''
        x['plain'] = norm_text(''.join(x['lines']))

    # 只留含名句的，顺手纠正标错的名句归属
    out = []
    for x in items:
        hits = [f for f in FAMOUS if f in x['plain']]
        if not hits:
            continue
        for f in hits:
            if f in TITLE_FIX:
                x['author'], x['title'] = TITLE_FIX[f]
                break
        x['hits'] = hits
        out.append(x)

    # 同一首诗在数据里往往有多个版本（《将进酒》和《鼓吹曲辞 将进酒》），
    # 按「作者+首句」去重，优先留篇名干净、有作者的
    def score(x):
        return (0 if any(x['title'].startswith(p) for p in YUE_PREFIX) else 1,
                1 if x['author'] else 0,
                len(x['title']))

    best = {}
    for x in out:
        key = (x['author'], norm_text(x['lines'][0])[:12])
        if key not in best or score(x) > score(best[key]):
            best[key] = x
    # 作者为空的和有作者的会分成两个 key，再去一次
    seen, uniq = set(), []
    for x in sorted(best.values(), key=lambda y: -score(y)[0]):
        k = norm_text(x['lines'][0])[:12]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    return uniq


class Gen:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.poems = load_poems()
        self.authors = collections.Counter(x['author'] for x in self.poems if x['author'])
        self.all_lines = [(bare(l), x['kind']) for x in self.poems for l in x['lines']]
        self.n = 0

    def _mk(self, stem, ans, distract, expl, diff=1):
        opts = list(distract) + [ans]
        self.rng.shuffle(opts)
        self.n += 1
        return dict(id='poem-%04d' % self.n, t='opt', topic='诗词', stem=stem,
                    opts=opts, ans='ABCD'[opts.index(ans)], expl=expl, diff=diff)

    def _same_len(self, target, k=3, kind=None):
        n = len(target)
        pool = [l for l, kd in self.all_lines
                if len(l) == n and l != target and (kind is None or kd == kind)]
        pool = list(dict.fromkeys(pool))
        if len(pool) < k:
            return None
        return self.rng.sample(pool, k)

    def next_line(self, poem):
        """上句选下句。优先选含名句的那一对，这样上半句观众认识。"""
        if poem['kind'] != '唐':
            return None      # 词是长短句，拼上下句会很怪
        lines = [bare(l) for l in poem['lines']]
        pairs = []
        for i in range(0, len(lines) - 1, 2):   # 只配同一联，0-1 / 2-3
            up, dn = lines[i], lines[i + 1]
            if not (4 <= len(up) <= 9 and abs(len(up) - len(dn)) <= 1):
                continue
            score = 2 if any(f in up for f in poem['hits']) else 0
            pairs.append((score, i, up, dn))
        if not pairs:
            return None
        pairs.sort(key=lambda t: -t[0])
        _, i, up, dn = pairs[0] if pairs[0][0] else self.rng.choice(pairs)
        ds = self._same_len(dn, kind='唐')
        if not ds:
            return None
        stem = '「%s」的下一句是？' % up
        expl = '出自%s《%s》，全句为「%s，%s」。' % (
            poem['author'] or '', poem['title'], up, dn)
        return self._mk(stem, dn, ds, expl, diff=1)


    def _couplet(self, poem, line):
        """给出含该句的那一联，解析里多一句原文比空说「是他的作品」有用。"""
        bare_lines = [bare(l) for l in poem['lines']]
        try:
            i = bare_lines.index(line)
        except ValueError:
            return ''
        j = i + 1 if i % 2 == 0 else i - 1
        if 0 <= j < len(bare_lines):
            pair = (line, bare_lines[j]) if i % 2 == 0 else (bare_lines[j], line)
            return '「%s，%s」。' % pair
        return '。'

    def who_author(self, poem):
        if not poem['author']:
            return None
        line = None
        for l in poem['lines']:
            if any(f in norm_text(l) for f in poem['hits']) and 5 <= len(bare(l)) <= 12:
                line = bare(l)
                break
        if not line:
            return None
        others = [a for a, _ in self.authors.most_common(30) if a != poem['author']]
        if len(others) < 3:
            return None
        stem = '「%s」的作者是谁？' % line
        expl = '出自%s《%s》，%s' % (poem['author'], poem['title'], self._couplet(poem, line))
        return self._mk(stem, poem['author'], self.rng.sample(others, 3), expl, diff=2)

    def author_dynasty(self, poem):
        """「这句的作者是哪个朝代的」——唐/宋之外不加干扰项，二元太容易猜。"""
        if not poem['author']:
            return None
        line = None
        for l in poem['lines']:
            if any(f in norm_text(l) for f in poem['hits']) and 5 <= len(bare(l)) <= 12:
                line = bare(l)
                break
        if not line:
            return None
        ds = [d for d in ('先秦', '汉', '唐', '宋', '元', '明', '清') if d != poem['kind']]
        return self._mk('「%s」的作者是哪个朝代的？' % line, poem['kind'],
                        self.rng.sample(ds, 3),
                        '%s是%s代%s，这句出自其《%s》。' % (poem['author'], poem['kind'],
                                    '词人' if poem['kind'] == '宋' else '诗人',
                                                     poem['title']), diff=2)

    def which_dynasty(self):
        song = [p for p in self.poems if p['kind'] == '宋']
        tang = [p for p in self.poems if p['kind'] == '唐']
        if not song or not tang:
            return None

        def famous_line(p):
            for l in p['lines']:
                if 5 <= len(bare(l)) <= 10 and any(f in norm_text(l) for f in p['hits']):
                    return bare(l)
            return None

        a = self.rng.choice(song)
        line = famous_line(a)
        if not line:
            return None
        ds = []
        for _ in range(20):
            l = famous_line(self.rng.choice(tang))
            if l and abs(len(l) - len(line)) <= 1 and l not in ds:
                ds.append(l)
            if len(ds) == 3:
                break
        if len(ds) < 3:
            return None
        stem = '以下哪一句出自宋词？'
        expl = '「%s」出自宋词《%s》，作者 %s。' % (line, a['title'], a['author'])
        return self._mk(stem, line, ds, expl, diff=2)


def build(n=30, seed=0):
    g = Gen(seed)
    out, pool = [], g.poems[:]
    g.rng.shuffle(pool)
    kinds = ['next', 'next', 'author', 'author_dyn']
    i = 0
    while len(out) < n and i < len(pool) * 4:
        p = pool[i % len(pool)]
        k = kinds[len(out) % len(kinds)]
        if k == 'next':
            r = g.next_line(p)
        elif k == 'author':
            r = g.who_author(p)
        elif k == 'author_dyn':
            r = g.author_dynasty(p)
        else:
            r = g.which_dynasty()
        if r:
            out.append(r)
        i += 1
    return out


def main():
    g = Gen(0)
    print('含名句的篇目：唐 %d / 宋 %d' % (
        sum(1 for p in g.poems if p['kind'] == '唐'),
        sum(1 for p in g.poems if p['kind'] == '宋')))
    items = build(150)
    for i, x in enumerate(items, 1):
        print('%2d. %s' % (i, x['stem']))
        print('    ' + '  '.join('%s.%s' % (k, v) for k, v in zip('ABCD', x['opts'])))
        print('    答案 %s ｜ %s' % (x['ans'], x['expl']))
    rows = [dict(id=x['id'], src='诗词', mod='唐诗宋词', topic='诗词', stem=x['stem'],
                 opts=[{'k': 'ABCD'[j], 'v': v} for j, v in enumerate(x['opts'])],
                 ans=x['ans'], expl=x['expl'], neg=False, year='', region='',
                 diff=x['diff']) for x in items]
    json.dump(rows, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n-> %s（%d 道）' % (OUT, len(rows)))


if __name__ == '__main__':
    main()
