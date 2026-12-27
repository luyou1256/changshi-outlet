# -*- coding: utf-8 -*-
"""事实表：把「排行榜」当题库用。

为什么不用题库：题库只记「最大的是谁」，记不了「第二大的是谁」。
一张排名表能生成「第 N 名 / 极值 / 下列哪个最大」一整套变体，答案是从数据排出来的，
不用人核，也不会出现题库里那种「我国面积最大的省是四川省」的错。

表统一成 (名称, 数值)，加一张表就是往 TABLES 里追加一段。
数值取约数——问的是「谁最大」，不是「精确到个位」。
"""
import os
import io
import json
import random

HERE = os.path.dirname(os.path.abspath(__file__))
COUNTRIES = os.path.join(HERE, 'ext', 'countries.json')

# cat 类别 / dim 维度 / unit 单位 / adj 形容词 / items 从大到小
TABLES = {
    'peak': dict(cat='山峰', dim='海拔', unit='米', q='世界{rank}高的山峰是？', no_small=True, items=[
        ('珠穆朗玛峰', 8849), ('乔戈里峰', 8611), ('干城章嘉峰', 8586), ('洛子峰', 8516),
        ('马卡鲁峰', 8485), ('卓奥友峰', 8188), ('道拉吉里峰', 8167), ('马纳斯鲁峰', 8163),
        ('南迦帕尔巴特峰', 8126), ('安纳普尔纳峰', 8091),
    ]),
    'planet_size': dict(cat='行星', dim='直径', unit='公里', q='太阳系中直径{rank}大的行星是？', items=[
        ('木星', 139820), ('土星', 116460), ('天王星', 50724), ('海王星', 49244),
        ('地球', 12742), ('金星', 12104), ('火星', 6779), ('水星', 4879),
    ]),
    'planet_dist': dict(cat='行星', dim='离太阳的距离', unit='亿公里', q='太阳系中离太阳{rank}远的行星是？', items=[
        ('海王星', 44.98), ('天王星', 28.71), ('土星', 14.34), ('木星', 7.785),
        ('火星', 2.279), ('地球', 1.496), ('金星', 1.082), ('水星', 0.579),
    ]),
    'ocean': dict(cat='大洋', dim='面积', unit='万平方公里', q='世界{rank}大的大洋是？', items=[
        ('太平洋', 18134), ('大西洋', 9437), ('印度洋', 7056), ('南冰洋', 2196), ('北冰洋', 1406),
    ]),
    'trench': dict(cat='海沟', dim='深度', unit='米', q='世界{rank}深的海沟是？', no_small=True, items=[
        ('马里亚纳海沟', 11034), ('汤加海沟', 10882), ('千岛海沟', 10542),
        ('菲律宾海沟', 10540), ('日本海沟', 10374),
    ]),
    'lake': dict(cat='湖泊', dim='面积', unit='平方公里', q='世界面积{rank}大的湖泊是？', items=[
        ('里海', 371000), ('苏必利尔湖', 82100), ('维多利亚湖', 68870), ('休伦湖', 59600),
        ('密歇根湖', 58000), ('坦噶尼喀湖', 32900), ('贝加尔湖', 31500), ('大熊湖', 31000),
    ]),
    'lake_deep': dict(cat='湖泊', dim='深度', unit='米', q='世界{rank}深的湖泊是？', no_small=True, items=[
        ('贝加尔湖', 1642), ('坦噶尼喀湖', 1470), ('里海', 1025),
        ('沃斯托克湖', 1000), ('圣马丁湖', 836),
    ]),
    'desert': dict(cat='沙漠', dim='面积', unit='万平方公里', q='世界面积{rank}大的沙漠是？', items=[
        ('撒哈拉沙漠', 906), ('阿拉伯沙漠', 233), ('戈壁沙漠', 130), ('卡拉哈里沙漠', 90),
        ('塔克拉玛干沙漠', 33), ('阿塔卡马沙漠', 10.5),
    ]),
    'river': dict(cat='河流', dim='长度', unit='公里', q='世界{rank}长的河流是？', items=[
        ('尼罗河', 6650), ('亚马逊河', 6400), ('长江', 6300), ('密西西比河', 6020),
        ('黄河', 5464), ('鄂毕河', 5410), ('湄公河', 4880), ('刚果河', 4700),
    ]),
    'building': dict(cat='建筑', dim='高度', unit='米', q='世界{rank}高的建筑是？', no_small=True, items=[
        ('哈利法塔', 828), ('默迪卡118', 679), ('上海中心大厦', 632), ('麦加皇家钟塔', 601),
        ('深圳平安金融中心', 599), ('广州周大福金融中心', 530), ('台北101', 508),
    ]),
    'waterfall': dict(cat='瀑布', dim='落差', unit='米', q='世界{rank}高的瀑布是？', no_small=True, items=[
        ('安赫尔瀑布', 979), ('图盖拉瀑布', 948), ('三姐妹瀑布', 914),
        ('奥林达瀑布', 900), ('尤姆比利亚瀑布', 896),
    ]),
    'animal_speed': dict(cat='动物', dim='奔跑时速', unit='公里', q='世界奔跑{rank}快的动物是？', items=[
        ('猎豹', 110), ('叉角羚', 88), ('跳羚', 88), ('蓝角马', 80),
        ('狮子', 80), ('汤氏瞪羚', 76), ('灰狗', 72),
    ]),
    'animal_weight': dict(cat='动物', dim='体重', unit='吨', q='世界{rank}重的动物是？', items=[
        ('蓝鲸', 150), ('非洲象', 6), ('犀牛', 2.3), ('河马', 1.5), ('长颈鹿', 1.2),
    ]),
    'language': dict(cat='语言', dim='母语使用人数', unit='亿人', q='世界母语使用人数{rank}多的语言是？', items=[
        ('汉语', 9.4), ('西班牙语', 4.85), ('英语', 3.8), ('印地语', 3.45),
        ('阿拉伯语', 2.7), ('葡萄牙语', 2.6), ('孟加拉语', 2.3), ('俄语', 1.7),
    ]),
    'element': dict(cat='元素', dim='原子序数', unit='', asc=True, q='原子序数{rank}小的元素是？', items=[
        ('氢', 1), ('氦', 2), ('锂', 3), ('铍', 4), ('硼', 5), ('碳', 6), ('氮', 7),
        ('氧', 8), ('氟', 9), ('氖', 10), ('钠', 11), ('镁', 12), ('铝', 13), ('硅', 14),
        ('磷', 15), ('硫', 16), ('氯', 17), ('氩', 18), ('钾', 19), ('钙', 20),
    ]),
    'dinosaur': dict(cat='恐龙', dim='体长', unit='米', q='世界{rank}长的恐龙是？', items=[
        ('阿根廷龙', 35), ('梁龙', 27), ('腕龙', 26), ('霸王龙', 12),
        ('三角龙', 9), ('剑龙', 9), ('迅猛龙', 2),
    ]),
    'instrument': dict(cat='乐器', dim='弦数', unit='根', q='{rank}多弦的乐器是？', items=[
        ('竖琴', 47), ('古筝', 21), ('吉他', 6), ('琵琶', 4), ('小提琴', 4),
        ('二胡', 2), ('马头琴', 2),
    ]),
    'chili': dict(cat='辣椒', dim='辣度', unit='万斯科维尔', q='下列辣椒中，辣度最高的是？',
                  only_compare=True, items=[
        ('卡罗莱纳死神', 220), ('特立尼达蝎子', 146), ('哈瓦那辣椒', 35),
        ('朝天椒', 5), ('墨西哥辣椒', 0.5), ('甜椒', 0),
    ]),
    'mohs': dict(cat='矿物', dim='莫氏硬度', unit='', q='下列矿物中，硬度最大的是？',
                 only_compare=True, items=[
        ('金刚石', 10), ('刚玉', 9), ('黄玉', 8), ('石英', 7), ('正长石', 6),
        ('磷灰石', 5), ('萤石', 4), ('方解石', 3), ('石膏', 2), ('滑石', 1),
    ]),
    # 建筑只做「建成最早/最晚」的对比，不问「世界最早的建筑」——金字塔、巨石阵那些没算进来
    'structure': dict(cat='建筑', dim='建成年代', unit='年', q_skip=True, only_compare=True,
                      asc=True, items=[
        ('罗马斗兽场', 80), ('巴黎圣母院', 1345), ('故宫', 1420), ('圣彼得大教堂', 1626),
        ('泰姬陵', 1653), ('凡尔赛宫', 1682), ('自由女神像', 1886), ('埃菲尔铁塔', 1889),
        ('帝国大厦', 1931), ('悉尼歌剧院', 1973),
    ]),
    'bridge': dict(cat='桥梁', dim='主跨', unit='米', q='世界主跨{rank}长的桥梁是？', no_small=True, items=[
        ('明石海峡大桥', 1991), ('西堠门大桥', 1650), ('大贝尔特桥', 1624),
        ('润扬长江大桥', 1490), ('南京长江四桥', 1418), ('江阴长江大桥', 1385),
    ]),
}

# 中国地理：按类别分池，干扰项必须同类
CHINA_POOL = {
    '河流': [('长江', 6300, '公里'), ('黄河', 5464, '公里'), ('黑龙江', 4370, '公里'),
             ('珠江', 2320, '公里'), ('雅鲁藏布江', 2057, '公里')],
    '湖泊': [('青海湖', 4583, '平方公里'), ('鄱阳湖', 3150, '平方公里'),
             ('洞庭湖', 2579, '平方公里'), ('太湖', 2338, '平方公里'),
             ('呼伦湖', 2339, '平方公里')],
    '岛屿': [('台湾岛', 35873, '平方公里'), ('海南岛', 33900, '平方公里'),
             ('崇明岛', 1267, '平方公里'), ('舟山岛', 502, '平方公里')],
    '沙漠': [('塔克拉玛干沙漠', 330000, '平方公里'), ('古尔班通古特沙漠', 48800, '平方公里'),
             ('巴丹吉林沙漠', 44300, '平方公里'), ('腾格里沙漠', 36700, '平方公里')],
}

CHINA_Q = [
    ('河流', '最长的河流', '长江'),
    ('河流', '第二长的河流', '黄河'),
    ('湖泊', '最大的湖泊', '青海湖'),
    ('湖泊', '最大的淡水湖', '鄱阳湖'),
    ('岛屿', '最大的岛屿', '台湾岛'),
    ('岛屿', '第二大的岛屿', '海南岛'),
    ('沙漠', '最大的沙漠', '塔克拉玛干沙漠'),
]

# 世界名画：作品 -> 作者。只收中国观众认得的；两幅同作者是为了能出「以下哪幅是X的作品」
PAINTINGS = [
    ('蒙娜丽莎', '达·芬奇', '卢浮宫三宝之一，画中人是佛罗伦萨商人焦孔多的妻子。'),
    ('最后的晚餐', '达·芬奇', '画在米兰恩宠圣母修道院餐厅墙上，耶稣说「你们中有一个人要出卖我」。'),
    ('向日葵', '梵高', '梵高在阿尔勒为迎接高更画的系列，用铬黄表现阳光。'),
    ('星月夜', '梵高', '梵高在圣雷米精神病院窗外写生，漩涡状的夜空是他发病期间所作。'),
    ('呐喊', '蒙克', '蒙克在奥斯陆峡湾边感到「一声巨大的呐喊穿过自然」，据此画成。'),
    ('格尔尼卡', '毕加索', '为抗议1937年德军轰炸西班牙小镇格尔尼卡而作，黑白灰三色。'),
    ('戴珍珠耳环的少女', '维米尔', '荷兰小画派代表，少女回眸的瞬间，被称为「北方的蒙娜丽莎」。'),
    ('日出·印象', '莫奈', '这幅画在1874年落选沙龙展展出，评论家借此嘲讽，印象派由此得名。'),
    ('睡莲', '莫奈', '莫奈晚年在自己吉维尼花园的池塘边画了约250幅睡莲。'),
    ('大碗岛的星期天下午', '修拉', '用无数色点拼成，是点彩派的代表作。'),
    ('自由引导人民', '德拉克洛瓦', '纪念1830年七月革命，举旗的妇女象征自由。'),
    ('拾穗者', '米勒', '画三个农妇在收割后的田里捡麦穗，是现实主义代表作。'),
    ('维纳斯的诞生', '波提切利', '维纳斯踩着贝壳从海中升起，西风神把她吹向岸边。'),
    ('雅典学院', '拉斐尔', '梵蒂冈签字厅壁画，柏拉图和亚里士多德居中，拉斐尔把自己画在右下角。'),
    ('创世纪', '米开朗基罗', '西斯廷礼拜堂天顶画，中间一幅是《创造亚当》，两指将触未触。'),
    ('夜巡', '伦勃朗', '民兵队群像，因明暗对比强烈被称为「夜巡」，其实画的是白天。'),
    ('记忆的永恒', '达利', '三只瘫软的钟表挂在树枝和桌沿，是超现实主义的标志图像。'),
    ('吻', '克里姆特', '金色背景中相拥的男女，用了金箔，属维也纳分离派。'),
    ('清明上河图', '张择端', '北宋汴京的市井长卷，虹桥一段最著名。'),
    ('千里江山图', '王希孟', '北宋青绿山水长卷，作者作画时年仅十八。'),
    ('富春山居图', '黄公望', '元代水墨长卷，清初被烧成两段，现分藏浙江省博与台北故宫。'),
    ('洛神赋图', '顾恺之', '根据曹植《洛神赋》所作，原作已佚，现存宋摹本。'),
]

MYTH = [
    ('女娲', '炼五色石补天', '天塌地陷，女娲炼五色石补天，又斩鳌足撑起四极。'),
    ('盘古', '开天辟地', '盘古在混沌中沉睡一万八千年，醒来劈开天地，死后身体化为山川日月。'),
    ('后羿', '射落九日', '天上十日并出，后羿射落九个，只留一个照耀人间。'),
    ('嫦娥', '奔月', '嫦娥吞下不死药，飞升月宫，与后羿两地相隔。'),
    ('夸父', '逐日', '夸父追赶太阳，渴死在路上，手杖化为一片桃林。'),
    ('精卫', '填海', '炎帝之女溺死东海，化为精卫鸟，衔木石填海不休。'),
    ('神农', '尝百草', '神农尝遍百草，一日中毒七十次，为后世留下医药之始。'),
    ('大禹', '治水', '大禹治水十三年，三过家门而不入，终以疏导之法平息水患。'),
    ('共工', '怒触不周山', '共工与颛顼争位失败，怒撞不周山，天柱折断，天倾西北。'),
    ('伏羲', '画八卦', '伏羲观天察地，画八卦以通神明之德，被奉为人文始祖。'),
]

RANK_CN = ['最', '第二', '第三']


def area_note(name, area):
    if area >= 10000:
        return '%s的面积约 %s 万平方公里。' % (name, round(area / 10000))
    return '%s的面积只有 %s 平方公里。' % (name, round(area, 1))


def load_countries():
    d = json.load(io.open(COUNTRIES, encoding='utf-8'))
    rows = []
    for x in d:
        if not x.get('independent'):
            continue
        zh = x.get('translations', {}).get('zho', {}).get('common')
        if not zh or not x.get('area'):
            continue
        rows.append((zh, x['area'], bool(x.get('landlocked')),
                     x.get('region'), x.get('subregion')))
    rows.sort(key=lambda r: -r[1])
    return rows


class Gen:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.countries = load_countries()
        self.n = 0

    def _mk(self, topic, stem, ans, distract, expl, diff=1):
        opts = list(distract) + [ans]
        self.rng.shuffle(opts)
        self.n += 1
        return dict(id='fact-%04d' % self.n, t='opt', topic=topic, stem=stem,
                    opts=opts, ans='ABCD'[opts.index(ans)], expl=expl, diff=diff)

    def rank(self, key, i=0):
        t = TABLES[key]
        items = t['items']
        name, val = items[i]
        # 下一名和自己数值相同就没法问「第二」，并列时跳过
        if i + 1 < len(items) and abs(items[i + 1][1] - val) < 1e-9:
            return None
        others = [n for n, _ in items if n != name]
        if len(others) < 3:
            return None
        unit = (' ' + t['unit']) if t['unit'] else ''
        stem = t['q'].format(rank=RANK_CN[i])
        expl = '%s%s约 %s%s。' % (name, t['dim'], val, unit)
        return self._mk('常识', stem, name, self.rng.sample(others, 3), expl,
                        diff=0 if i == 0 else 1)

    def extreme(self, key):
        """极值。问「最小」时干扰项也要取小的，否则三个大的摆着，一眼排除。"""
        t = TABLES[key]
        if t.get('no_small'):
            return None       # 只收了前十名的表，问"最小"没有意义
        items = t['items']
        small = not t.get('asc')
        pick = items[-1] if small else items[0]
        if sum(1 for _, v in items if abs(v - pick[1]) < 1e-9) > 1:
            return None          # 有并列，问「最小」会出两个正确选项
        window = items[-4:] if small else items[:4]
        others = [n for n, _ in window if n != pick[0]]
        if len(others) < 3:
            others = [n for n, _ in items if n != pick[0]][-3:]
        unit = (' ' + t['unit']) if t['unit'] else ''
        stem = '下列%s中，%s最小的是？' % (t['cat'], t['dim'])
        stem = stem.replace('原子序数最小', '原子序数最小')
        return self._mk('常识', stem, pick[0], self.rng.sample(others, 3),
                        '%s%s约 %s%s，是其中最小的。' % (pick[0], t['dim'], pick[1], unit), diff=1)

    def compare(self, key):
        """「下列 X 中，Y 最大的是」——考的是排序，不只考第一名。"""
        t = TABLES[key]
        items = t['items']
        if len(items) < 4:
            return None
        picks = self.rng.sample(items, 4)
        top = min(picks, key=lambda x: x[1]) if t.get('asc') else max(picks, key=lambda x: x[1])
        if sum(1 for _, v in picks if abs(v - top[1]) < 1e-9) > 1:
            return None          # 并列，跳过
        unit = (' ' + t['unit']) if t['unit'] else ''
        others = [n for n, _ in picks if n != top[0]]
        word = ('最' + t.get('adj', '大')) if not t.get('asc') else '最小'
        stem = '下列%s中，%s%s的是？' % (t['cat'], t['dim'], word)
        expl = '%s%s约 %s%s，在四项中居首。' % (top[0], t['dim'], top[1], unit)
        return self._mk('常识', stem, top[0], others, expl, diff=2)


    # ── 名画 ──
    def painting_author(self, i):
        work, author, note = PAINTINGS[i]
        others = list(dict.fromkeys(a for _, a, _ in PAINTINGS if a != author))
        if len(others) < 3:
            return None
        return self._mk('常识', '名画《%s》的作者是？' % work, author,
                        self.rng.sample(others, 3), note, diff=1)

    def painter_works(self, author):
        """「以下哪幅是梵高的作品」——反向问，防背答案。"""
        mine = [w for w, a, _ in PAINTINGS if a == author]
        others = [w for w, a, _ in PAINTINGS if a != author]
        if not mine or len(others) < 3:
            return None
        pick = self.rng.choice(mine)
        note = [n for w, a, n in PAINTINGS if w == pick][0]
        return self._mk('常识', '以下哪幅画是%s的作品？' % author, pick,
                        self.rng.sample(others, 3), note, diff=2)

    # ── 建筑年代：只做「最早/最晚」对比 ──
    def structure_compare(self):
        t = TABLES['structure']
        picks = self.rng.sample(t['items'], 4)
        old = min(picks, key=lambda x: x[1])
        others = [n for n, _ in picks if n != old[0]]
        return self._mk('常识', '下列建筑中，建成最早的是？', old[0], others,
                        '%s约建于 %d 年，是四项中最早的。' % (old[0], old[1]), diff=2)

    def country_rank(self, idx, band=18):
        rows = self.countries
        name, area = rows[idx][0], rows[idx][1]
        pool = [r[0] for r in rows[:band] if r[0] != name]
        stem = '世界上面积%s的国家是？' % {0: '最大', 1: '第二大', 2: '第三大'}[idx]
        return self._mk('地理', stem, name, self.rng.sample(pool, 3),
                        area_note(name, area), diff=0)

    def country_extreme(self, landlocked=False, smallest=False, region=None, label=None):
        rows = self.countries
        if landlocked:
            rows = [r for r in rows if r[2]]
        if region:
            rows = [r for r in rows if r[3] == region]
        target = rows[-1] if smallest else rows[0]
        band = 8 if region else 20
        window = rows[-band:] if smallest else rows[:band]
        pool = [r[0] for r in window if r[0] != target[0]]
        if len(pool) < 3:
            pool = [r[0] for r in self.countries if r[0] != target[0]][:20]
        stem = label or ('世界上面积最小的国家是？' if smallest else
                         ('世界上面积最大的内陆国是？' if landlocked else '世界上面积最大的国家是？'))
        return self._mk('地理', stem, target[0], self.rng.sample(pool, 3),
                        area_note(target[0], target[1]), diff=0)

    def china_geo(self, i):
        cat, label, name = CHINA_Q[i]
        pool = CHINA_POOL[cat]
        val, unit = [(v, u) for n, v, u in pool if n == name][0]
        others = [n for n, _, _ in pool if n != name]
        return self._mk('地理', '我国%s是？' % label, name, self.rng.sample(others, 3),
                        '%s，%s %s。' % (name, format(val, ','), unit), diff=0)

    def myth(self, i):
        name, deed, note = MYTH[i]
        others = [m[0] for m in MYTH if m[0] != name]
        return self._mk('神话', '「%s」是哪位神话人物的故事？' % deed, name,
                        self.rng.sample(others, 3), note, diff=0)

    def myth_reverse(self, i):
        name, deed, note = MYTH[i]
        others = [m[1] for m in MYTH if m[0] != name]
        return self._mk('神话', '%s的主要事迹是？' % name, deed,
                        self.rng.sample(others, 3), note, diff=1)


def build(seed=0):
    g = Gen(seed)
    out = []

    for key in TABLES:
        t = TABLES[key]
        if key == 'structure':
            continue      # 建筑走下面专门的「建成最早/最晚」，别用通用句式
        if t.get('only_compare'):
            # 这类只问「最」（最辣 / 最硬），不问第二第三
            for _ in range(4):
                r = g.compare(key)
                if r:
                    out.append(r)
            continue
        for i in (0, 1):
            r = g.rank(key, i)
            if r:
                out.append(r)
        r = g.extreme(key)
        if r:
            out.append(r)
        r = g.compare(key)
        if r:
            out.append(r)

    # 建筑：只做「建成最早/最晚」，不问排名
    for _ in range(3):
        out.append(g.structure_compare())
    t = TABLES['structure']
    for _ in range(2):
        picks = g.rng.sample(t['items'], 4)
        new_ = max(picks, key=lambda x: x[1])
        others = [n for n, _ in picks if n != new_[0]]
        out.append(g._mk('常识', '下列建筑中，建成最晚的是？', new_[0], others,
                         '%s约建成于 %d 年，是四项中最晚的。' % (new_[0], new_[1]), diff=2))

    # 名画：正问作者 + 反问作品
    for i in range(len(PAINTINGS)):
        r = g.painting_author(i)
        if r:
            out.append(r)
    for author in dict.fromkeys(a for _, a, _ in PAINTINGS):
        r = g.painter_works(author)
        if r:
            out.append(r)

    for i in range(3):
        out.append(g.country_rank(i))
    out.append(g.country_extreme(landlocked=True))
    out.append(g.country_extreme(smallest=True))
    out.append(g.country_extreme(region='Asia', label='亚洲面积最大的国家是？'))
    out.append(g.country_extreme(region='Africa', label='非洲面积最大的国家是？'))
    out.append(g.country_extreme(region='Oceania', label='大洋洲面积最大的国家是？'))

    for i in range(len(CHINA_Q)):
        out.append(g.china_geo(i))
    for i in range(len(MYTH)):
        out.append(g.myth(i))
    for i in range(4):
        out.append(g.myth_reverse(i))

    seen, uniq = set(), []
    for x in out:
        if not x or x['stem'] in seen:
            continue
        seen.add(x['stem'])
        uniq.append(x)
    return uniq


def main(show=24):
    items = build()
    for i, x in enumerate(items[:show], 1):
        print('%2d. [%s] %s' % (i, x['topic'], x['stem']))
        print('    ' + '  '.join('%s.%s' % (k, v) for k, v in zip('ABCD', x['opts'])))
        print('    答案 %s ｜ %s' % (x['ans'], x['expl']))
    rows = [dict(id=x['id'], src='事实', mod='排行榜', topic=x['topic'], stem=x['stem'],
                 opts=[{'k': 'ABCD'[j], 'v': v} for j, v in enumerate(x['opts'])],
                 ans=x['ans'], expl=x['expl'], neg=False, year='', region='',
                 diff=x['diff']) for x in items]
    json.dump(rows, io.open(os.path.join(HERE, 'facts-unified.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('\n-> facts-unified.json（%d 道，%d 张表）' % (len(rows), len(TABLES)))


if __name__ == '__main__':
    main()
