# -*- coding: utf-8 -*-
"""把汇总文案清洗成题库 huizong-bank.json，并按题材分好类。

跟家国那批的区别：这批题干/答案/解析都是现成的，只有 3 件事要做——
1 剔掉不能上片的：口算题（来不及算）、错别字辨析（干扰项读音一样，配音分不出）、
  图上才成立的、答案会随时间变的、政治理论类的（口径会变，且不是常识）
2 判重：这批 1600 多道里有大量重复（同一个「之父」在不同期里各问一遍），
  和已有题库也撞得厉害
3 分类：主题名太杂（「国情、地理与科学常识」这种），按题干关键词逐题判，主题名只做兜底
"""
import io
import os
import re
import json
import difflib
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, 'huizong-raw.json')
OUT = os.path.join(HERE, 'huizong-bank.json')

EXIST = ('unified.json', 'mh-unified.json', 'k12-unified.json', 'facts-unified.json',
         'classics-unified.json', 'poem-unified.json', 'song-unified.json',
         'jiaguo-unified.json')

# 整期不要
DROP_THEME = ('口算', '四则混合运算', '错别字', '马克思主义哲学', '习近平新时代',
              '政治理论常识', '时政常识', '网络流行语')

# 政治口径 / 会过时的说法：这类题放进快问快答，两年后答案就变
POLITIC = ('党的建设', '党性', '党的作风', '社会主义核心价值', '新时代', '中国式现代化',
           '五年规划', '十四五', '十五五', '乡村振兴', '三农', '民族复兴', '依法治国',
           '共同富裕', '新发展理念', '总体国家安全观', '中国共产党的领导', '党的宗旨',
           '党的基本路线', '党的群众路线', '党的思想路线', '党的最高理想')
TIME = ('今年', '去年', '目前', '当前', '截至', '2026年', '2025年', '最新', '现任',
        '十四五', '十五五', '党的二十大', '建党百年', '本届')
FIG = ('下图', '上图', '如图', '图中', '图片', '下表', '表格', '这张图', '所示')

# 逐题分类：按题干里的关键词打分，取分最高的
RULES = [
    ('诗词', ('诗句', '下一句', '上一句', '补全', '出自谁', '诗的作者', '词的作者',
              '名句', '古诗', '宋词', '唐诗', '《静夜思》', '诗仙', '诗圣')),
    ('古文', ('论语', '孟子', '庄子', '史记', '左传', '资治通鉴', '文言文', '典籍',
              '名著', '红楼梦', '西游记', '水浒', '三国演义', '作者是')),
    ('地理', ('省', '市', '县', '自治区', '简称', '省会', '首都', '山脉', '河流',
              '湖泊', '海洋', '高原', '盆地', '平原', '沙漠', '半岛', '岛屿', '洲',
              '经纬', '气候', '海拔', '国界', '大洲', '行政区')),
    ('国情', ('宪法', '国旗', '国歌', '国徽', '首都', '制度', '共青团', '少先队',
              '人民币', '人民代表大会', '国务院', '政协', '民族', '国体', '政体',
              '国家机构', '国旗法', '公民', '主权', '领土')),
    ('历史', ('朝代', '皇帝', '王朝', '战役', '事变', '起义', '战争', '革命',
              '年间', '世纪', '条约', '抗日战争', '长征', '解放', '建国', '民国',
              '隋', '唐', '宋', '元', '明', '清', '秦', '汉', '三国', '共产党',
              '红军', '侵略', '沦陷', '大屠杀', '先烈', '根据地的')),
    ('法律', ('法律规定', '违法', '犯罪', '刑法', '民法', '条例', '处罚', '判', '诉讼')),
    ('科学', ('动物', '植物', '人体', '细胞', '元素', '物理', '化学', '生物',
              '天体', '行星', '血液', '器官', '基因', '昆虫', '海洋生物')),
    ('生活', ('消防', '起火', '火灾', '厨房', '电器', '触电', '急救', '安全',
              '燃气', '煤气', '食物', '保存', '洗涤')),
    ('文化', ('成语', '俗语', '谚语', '传统', '节日', '习俗', '称谓', '文房四宝',
              '四大', '典故', '非遗', '京剧', '戏曲', '生肖', '二十四节气', '神话')),
]

# 主题名兜底
THEME_HINT = [
    ('诗词', ('古诗', '诗名', '词名', '名句')),
    ('地理', ('地理', '地名', '行政区划')),
    ('历史', ('史', '南京大屠杀', '抗美援朝', '长征', '731', '三国', '王朝', '年表',
              '人物', '英雄', '楷模')),
    ('文化', ('传统', '文化', '典籍', '文学', '俗语', '成语', '神话', '称谓', '名著')),
    ('国情', ('国情', '宪法', '国旗', '共青团', '少先队', '人民币', '国家象征',
              '爱国主义', '党史', '国史')),
    ('科学', ('动物', '科学', '人体', '自然')),
    ('生活', ('消防', '生活', '安全')),
]


def norm(s):
    return re.sub(r'[\s，。、；：？！,.;:?!（）()「」『』“”"\'’‘《》]+', '', s or '')


def grams(s, k=5):
    s = norm(s)
    return {s[i:i + k] for i in range(max(0, len(s) - k + 1))}


def bigrams(s):
    s = norm(s)
    return {s[i:i + 2] for i in range(max(0, len(s) - 1))}


def same(a, aa, b, ba):
    """同一道题的两种问法：答案一样 + 题干高度重合。"""
    if norm(aa) != norm(ba) or not norm(aa):
        return False
    x, y = bigrams(a), bigrams(b)
    if x and y and len(x & y) / len(x | y) >= 0.66:
        return True
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= 0.62


def classify(stem, theme):
    best, score = '', 0
    for topic, words in RULES:
        n = sum(1 for w in words if w in stem)
        if n > score:
            best, score = topic, n
    if score:
        return best
    for topic, words in THEME_HINT:
        if any(w in theme for w in words):
            return topic
    return '常识'


class Index:
    """5-gram 倒排，判重时只比命中的那几条，不然 6900×1600 次建集合太慢。"""

    def __init__(self):
        self.post = collections.defaultdict(list)
        self.items = []

    def add(self, stem, ans):
        i = len(self.items)
        self.items.append((stem, ans))
        for g in grams(stem):
            self.post[g].append(i)

    def hit(self, stem, ans):
        cand = set()
        for g in grams(stem):
            cand.update(self.post.get(g, ()))
        for i in cand:
            s, a = self.items[i]
            if same(stem, ans, s, a):
                return True
        return False


def main():
    rows = json.load(io.open(RAW, encoding='utf-8'))
    idx = Index()
    for f in EXIST:
        p = os.path.join(HERE, f)
        if not os.path.exists(p):
            continue
        for x in json.load(io.open(p, encoding='utf-8')):
            opts = [o['v'] for o in (x.get('opts') or [])]
            at = ''
            if len(opts) == 4 and x.get('ans') in 'ABCD':
                at = opts['ABCD'.index(x['ans'])]
            if x.get('stem'):
                idx.add(x['stem'], at)
    print('已有题库 %d 条' % len(idx.items))

    stat = collections.Counter()
    kept = []
    for r in rows:
        stat['原始'] += 1
        if any(k in r['theme'] for k in DROP_THEME):
            stat['整期不要'] += 1
            continue
        stem, ans, expl = r['stem'], r['ans'], r['expl']
        if not ans:
            stat['答案为空'] += 1
            continue
        if not (6 <= len(stem) <= 40):
            stat['题干长度'] += 1
            continue
        if not (1 <= len(ans) <= 11):
            stat['答案太长'] += 1
            continue
        if any(w in stem for w in FIG):
            stat['指向图片'] += 1
            continue
        if any(w in stem for w in POLITIC):
            stat['政治口径'] += 1
            continue
        if any(w in stem for w in TIME):
            stat['会过时'] += 1
            continue
        if re.search(r'\d\s*[-+×÷*/]\s*\d|等于多少|口算', stem):
            stat['算术题'] += 1
            continue
        if re.search(r'^(下列|以下|下面)', stem) and ('正确' in stem or '错误' in stem):
            # 「下列成语书写正确的是」这类靠字形分辨，配音念不出差别
            stat['靠字形分辨'] += 1
            continue
        if idx.hit(stem, ans):
            stat['重复'] += 1
            continue
        topic = classify(stem, r['theme'])
        idx.add(stem, ans)
        kept.append(dict(id='hz-%04d' % (len(kept) + 1), src='合集', topic=topic,
                         stem=stem, ans=ans, expl=expl, from_=r['theme']))

    json.dump(kept, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print()
    for k, v in stat.most_common():
        if k == '原始':
            continue
        print('  剔除 %-12s %d' % (k, v))
    print('\n保留 %d 道' % len(kept))
    print('题材', dict(collections.Counter(x['topic'] for x in kept).most_common()))
    print('有解析的 %d' % sum(1 for x in kept if x['expl']))
    print()
    for t in ('历史', '国情', '地理', '文化', '诗词', '古文', '科学', '生活', '法律', '常识'):
        sub = [x for x in kept if x['topic'] == t][:3]
        if sub:
            print('[' + t + ']')
            for x in sub:
                print('   %s → %s' % (x['stem'][:38], x['ans'][:12]))


if __name__ == '__main__':
    main()
