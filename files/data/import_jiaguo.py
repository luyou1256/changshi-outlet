# -*- coding: utf-8 -*-
"""把 parse_jiaguo.py 拆出来的原始题清洗成题库 jiaguo-bank.json。

三类处理，顺序不能乱：
1) 整期剔除：02/03 是「看轮廓猜省份」，04 是「看图识美景」——原声把答案念在
   谜面里（「断桥残雪映湖光这处盛景是杭州西湖」），没有图就只剩一句陈述；
   21 期讲十五五规划，ASR 把「二零三零」念成「二零二零」，答案本身就是错的；
   31 期整期是「二零二六年是多少周年」，过一年全废。
2) 逐条改写/剔除：ASR 把「省级行政区」念成「省级行政趋势」、把「是」念成
   「时/式/室」、把「中国雨极」念成「中国雨级」，这类只改字；
   还有几条答案本身是错的（彭城→深圳、人口最多国家→日本、第二大岛→青藏高原），
   直接剔掉，不猜。
3) 机械判重：跟已有题库（6488 条题干）撞题的删掉，同批内部撞题的删掉。
"""
import io
import os
import re
import json
import collections
import difflib

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, 'jiaguo-raw.json')
OUT = os.path.join(HERE, 'jiaguo-bank.json')

EXIST = ('unified.json', 'mh-unified.json', 'k12-unified.json', 'facts-unified.json',
         'classics-unified.json', 'poem-unified.json')

TOPICS = ('地理', '历史', '国情', '文化')

DROP_FILES = {'04', '21', '31'}

# ── 逐条改写：key = (期号, 题号)，value = 新题干；None 表示剔除 ──
FIX = {
    ('01', 15): ('我国面积最大的县是？', '若羌县'),
    ('01', 14): None,                                  # 天亮最早的是黑龙江抚远，不是深圳
    ('05', 6): None,                                  # 「嘉峪关属于哪一条长城的关隘」句式不通
    ('05', 9): '汴梁是古代名称，现在是哪座城市？',
    ('05', 10): '澶渊之盟里的澶渊在今天的河南哪座城市？',
    ('06', 15): '清晨草木上凝结露水的节气是？',        # 原句把答案「白露」念进了谜面
    ('06', 2): None,                                   # 干扰项里「谷雨」也讲得通降雨增多
    ('06', 15): None,                                  # 「寒露」同样说清晨凝露，选项不唯一
    ('06', 20): '开始飘雪的节气是？',                  # 同上，「小雪」
    ('07', 6): '芒种处在哪个季节？',                    # 原句「芒种芒麦上场芒种处在…」重复了节气名
    ('07', 8): '冬至吃汤圆的习俗主要流行于我国哪里？',
    ('08', 4): '代表暑气结束、炎热终止的节气是？',       # 原句「暑气结束炎热暑天慢慢终止」两句同义
    ('08', 6): None,                                   # 「一年最冷的节气」小寒大寒各有一说
    ('08', 10): None,                                  # 答案是一整串全称，选项里放不下
    ('09', 10): None,                                  # 坎儿井是人工暗渠，不是天然地下河
    ('15', 1): None,                                   # 彭城是徐州，不是深圳
    ('15', 2): '福建厦门海岛风光秀丽，它的别称是？',
    ('15', 4): '被誉为“油城”的是哪座城市？',
    ('15', 5): '辽宁抚顺以煤炭闻名，被誉为什么？',
    ('15', 8): '浙江古名禾兴、别称禾城的城市是？',
    ('15', 9): '广西自古被称为“龙城”的城市是？',
    ('18', 10): None,                                  # 「基本国测试」已碎，答案 18 字
    ('19', 3): '被称为“中国热极”的地方位于哪个盆地？',  # ASR 把 49.6 念丢成 19
    ('19', 10): None,                                  # 「不包含下面哪条江」依赖选项
    ('22', 3): None,                                   # 答案是「羊传说」，说不通
    ('23', 5): None,                                   # 「以下哪一项不属于」依赖选项
    ('25', 2): None,                                   # 人口最多的国家不是日本
    ('25', 10): None,                                  # 土耳其、俄罗斯都地跨亚欧，答案不唯一
    ('28', 6): '甲午战争中北洋水师全军覆没的战役是？',
    ('30', 1): None,                                   # 「下列属于非遗的是」：干扰项很可能也是非遗
    ('30', 3): '以苏绣、湘绣、粤绣、蜀绣四大流派著称的传统工艺是？',
    ('30', 6): None,                                   # 「下面不属于」依赖选项
    ('32', 1): '我国四大盆地中海拔最高的是？',
    ('32', 3): None,                                   # 第二大岛是海南岛，不是青藏高原
    ('32', 5): None,                                   # 「下列哪个山脉」与 10 期重复且依赖选项
    ('32', 9): '我国领土最西端位于哪里？',
    ('35', 6): '粉碎日军三个月灭亡中国妄想的会战是？',
    ('37', 4): None,                                   # 「四书不包含以下哪本书」依赖选项
    ('37', 9): None,                                   # 四大国粹口径不统一
    ('39', 12): '标志新民主主义革命开端的事件是？',
    ('41', 10): '我国加入世界贸易组织（WTO）的年份是？',
    ('42', 3): '中岳嵩山最著名的寺院是？',
    ('44', 3): '我国最高人民法院属于哪类机关？',
    ('44', 9): None,                                   # 「下列哪一项是基本义务」依赖选项
    ('19', 8): None,                                   # 「天府之国」关中平原也用，答案不唯一
    ('23', 2): None,                                   # 长城始建有春秋战国、西周两说
    ('33', 3): None,                                   # 定国庆日的是中央人民政府委员会第四次会议
    ('35', 9): None,                                   # 「超过多少万人」问法让二十万也成立
    ('35', 15): '从九一八事变算起，中国抗日战争一共进行了多少年？',
    ('37', 8): None,                                   # 剪纸算传统美术还是传统技艺，口径不一
    ('46', 2): None,                                   # 国花未正式确定
    ('46', 9): '我国的国家通用语言是？',
    # 题干太短（不足 8 字）在选题那关会被筛掉，补成完整问句
    ('22', 6): '福州的别称是什么？',
    ('27', 4): '我国的国歌是哪一首？',
    ('46', 1): '我国的国宝是什么动物？',
    ('46', 3): '我国的国树是什么树？',
    ('46', 4): '我国的国球是什么球？',
    ('46', 5): '我国的国色是什么颜色？',
    ('45', 7): '三山夹两盆描述的是哪个地区的地形？',
    ('48', 1): '被誉为中国航天之父、导弹之父的是？',
    ('51', 5): None,                                   # 题干被 ASR 拼成两个半句
    ('54', 6): '新文化运动兴起的标志性刊物是？',
    ('54', 7): '五四运动爆发的直接原因是？',
}

# ── 全局错字：ASR 把同音字念错的固定搭配 ──
TYPO = [
    ('省级行政趋势', '省级行政区'), ('地形趋势', '地形区'),
    ('节气时', '节气是'), ('节气式', '节气是'), ('节气室', '节气是'),
    ('中国雨级', '中国雨极'),
    ('亚马逊河', '亚马孙河'), ('长庐盐场', '长芦盐场'), ('长庐延长', '长芦盐场'),
    ('闻名他的称号', '闻名，它的称号'),
]

IMG_WORDS = ('轮廓', '如图', '看图', '图中', '下图', '上图', '看图识')

# 判重豁免：这两道跟同答案的题字面很像，但问的不是一回事，别被误删
#   01-5「我国有几个直辖市」≠「我国有几个一线城市」
#   24-9「管辖海域面积最大的省级行政区」≠「跨纬度最广的省级行政区」（答案都是海南）
KEEP = {('01', 5), ('24', 9)}


def norm(s):
    return re.sub(r'[\s，。、；：？！,.;:?!（）()“”"\'’‘《》]+', '', s or '')


def grams(s, k=5):
    s = norm(s)
    return {s[i:i + k] for i in range(max(0, len(s) - k + 1))}


def similar(a, b):
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return False
    small, big = (ga, gb) if len(ga) <= len(gb) else (gb, ga)
    return sum(1 for x in small if x in big) / len(small) >= 0.85


def bigrams(s):
    s = norm(s)
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))}


def same_fact(a, aa, b, ba):
    """同一道题的另一种问法：答案相同，且题干八成重合。

    只比题干会误杀——「春季的第一个节气」和「冬天的第一个节气」字面八成重合，
    却是两道题；加上「答案相同」这一条才安全。
    重合度两个口径取其一：二元组 Jaccard，或者 difflib 的相似比。
    后者能抓住「被称为诗仙的是」／「被誉为诗仙的古代诗人是」这种换词重问。
    """
    if norm(aa) != norm(ba) or not norm(aa):
        return False
    x, y = bigrams(a), bigrams(b)
    if not x or not y:
        return False
    if len(x & y) / len(x | y) >= 0.66:
        return True
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= 0.58


def squeeze(q, a):
    """把「……的是X？」里的 X 摘掉，再收拾句尾的「是/约」。"""
    body = q.rstrip('？?')
    a2 = norm(a)
    if a2 and body.replace(' ', '').endswith(a2) and len(body) > len(a) + 4:
        body = body[:-len(a)]
    # 「有多少个地级市是？」「面积大约是多少约？」——问句里已经有疑问词，尾巴上的连接字是多余的
    # 注意「归谁所有」的「有」不能删，那是词的一部分
    if re.search(r'(是|约|为)$', body) or (body.endswith('有') and not body.endswith('所有')):
        if re.search(r'(多少|几|什么|哪|谁|多[大小长高远])', body[:-1]):
            body = body[:-1]
    return body.rstrip('，、') + '？'


def main():
    rows = json.load(io.open(RAW, encoding='utf-8'))

    exist = []
    for f in EXIST:
        p = os.path.join(HERE, f)
        if not os.path.exists(p):
            continue
        for x in json.load(io.open(p, encoding='utf-8')):
            if not x.get('stem'):
                continue
            opts = [o['v'] for o in (x.get('opts') or [])]
            at = ''
            if opts and x.get('ans') in 'ABCD' and len(opts) == 4:
                at = opts['ABCD'.index(x['ans'])]
            exist.append((x['stem'], at))
    exist_g = [grams(s) for s, _ in exist]
    print('已有题库 %d 条题干' % len(exist_g))

    stat = collections.Counter()
    used_fix = set()
    kept = []
    for r in rows:
        stat['原始'] += 1
        fid, no = r['file'], r['no']
        if fid in DROP_FILES:
            stat['整期剔除'] += 1
            continue
        q, a = r['q'].strip(), r['a'].strip()
        key = (fid, no)
        if key in FIX:
            used_fix.add(key)
            v = FIX[key]
            if v is None:
                stat['逐条剔除'] += 1
                continue
            if isinstance(v, tuple):
                q, a = v
            else:
                q = v
        for bad, good in TYPO:
            q = q.replace(bad, good)
        q = re.sub(r'^请问', '', q)
        if not (6 <= len(q) <= 40):
            stat['题干长度'] += 1
            continue
        if not (1 <= len(a) <= 14):
            stat['答案长度'] += 1
            continue
        if r['q_cov'] < 0.5 and key not in FIX:
            stat['题干被重写'] += 1
            continue
        if not r['ans_in_src'] and not r['ans_guess_in_src']:
            stat['答案不在原文'] += 1
            continue
        if any(w in q for w in IMG_WORDS):
            stat['图上才成立'] += 1
            continue
        if re.search(r'多少周年', q):
            stat['周年会过时'] += 1
            continue
        if re.search(r'^(下列|以下|下面)|不包含下面', q):
            stat['依赖选项'] += 1
            continue
        if r['topic'] not in TOPICS:
            stat['题材不明'] += 1
            continue

        q = squeeze(q, a)
        if norm(a) in norm(q):          # 答案还留在题干里，这题就没得答了
            stat['答案露在题干'] += 1
            continue
        if not (6 <= len(q) <= 40):
            stat['题干长度'] += 1
            continue

        g = grams(q)
        dup = False
        if key not in KEEP:
            for (es, ea), eg in zip(exist, exist_g):
                if not g or not eg:
                    continue
                small, big = (g, eg) if len(g) <= len(eg) else (eg, g)
                if sum(1 for x in small if x in big) / len(small) >= 0.85:
                    dup = True
                    break
                if same_fact(q, a, es, ea):
                    dup = True
                    break
        if dup:
            stat['与已有题库重复'] += 1
            continue
        if key not in KEEP and any(similar(q, k['stem']) or same_fact(q, a, k['stem'], k['ans'])
                                   for k in kept):
            stat['同批重复'] += 1
            continue
        kept.append(dict(id='jg-%s%02d' % (fid, no), src='家国', topic=r['topic'],
                         stem=q, ans=a, expl='', from_=fid))

    miss = [k for k in FIX if k not in used_fix]
    assert not miss, '这些改写规则一条都没命中：%s' % miss

    json.dump(kept, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print()
    for k, v in stat.most_common():
        if k == '原始':
            continue
        print('  剔除 %-12s %d' % (k, v))
    print('\n保留 %d 道' % len(kept))
    print('题材', dict(collections.Counter(x['topic'] for x in kept).most_common()))
    print('答案长度', dict(sorted(collections.Counter(len(x['ans']) for x in kept).items())))


if __name__ == '__main__':
    main()
