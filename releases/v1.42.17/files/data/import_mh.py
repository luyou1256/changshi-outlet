# -*- coding: utf-8 -*-
"""把《百万英雄》题库清洗成可入库格式。

这批题的特点是「题干 + 唯一答案」，没有选项，所以对应的是「揭晓式」卡片：
出题 → 倒计时 → 揭晓答案，不做四选一。
"""
import io
import os
import re
import json
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'ext', 'mh', 'mh.json')
OUT = os.path.join(HERE, 'mh-bank.json')

# 时效性 / 地域性 / 多选表述
BAD_Q = ('今年', '目前', '最新', '现在', '去年', '我国现行', '截至', '目前为止')
MAYBE_MULTI = ('哪些', '哪几', '以下属于', '不属于', '不包括', '除了')
BAD_MARK = ('____', '（ ）', '（）', '\ufffd')

# OCR 常见脏字符：孤立的英文/数字混排、方块、连续标点
OCR_BAD = re.compile(r'[a-zA-Z]{3,}|\u25a1|\ufffd|\.{3,}|/{3,}|-{4,}')


def norm(s):
    s = s.replace('\u3000', ' ').replace('\xa0', ' ')
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def stem_ok(q):
    if not (6 <= len(q) <= 46):
        return False
    if any(b in q for b in BAD_Q + BAD_MARK + MAYBE_MULTI):
        return False
    if OCR_BAD.search(q):
        return False
    # 必须以问号或明确疑问词收尾，否则是半句
    if not (q.endswith(('?', '？')) or q.endswith('：') or
            re.search(r'(是什么|是哪|多少|哪一|哪位|哪个|哪年|何时|谁)$', q)):
        return False
    # 中文题干里夹着大段空格，说明原图有换行被吃
    if re.search(r'[\u4e00-\u9fa5] {2,}[\u4e00-\u9fa5]', q):
        return False
    return True


def ans_ok(a):
    if not (1 <= len(a) <= 18):
        return False
    if '、' in a:            # 多值，观众不知道选哪个
        return False
    if OCR_BAD.search(a):
        return False
    if a.count('，') >= 2:    # 答案是整句话，不适合揭晓
        return False
    return True


def bigrams(s, k=8):
    # 4 字太短：这批题大量以「下列哪个国家…」「以下不是…」开头，公共前缀会把不同题判成同一道
    return {s[i:i + k] for i in range(len(s) - k + 1)}


def dedupe(items):
    out, keys = [], []
    for x in items:
        k = bigrams(x['stem'])
        if any(k & y for y in keys):
            continue
        out.append(x)
        keys.append(k)
    return out


def guess_topic(q):
    """按关键词判题材。

    注意别用单字「年」「面积」这类——「成年」「乒乓球台面积」都会被误判成历史和地理，
    实测「下列哪种动物成年后体型最大」就被归到了历史。
    """
    rules = [
        (r'神话|传说|女娲|伏羲|后羿|嫦娥|夸父|精卫|盘古', '神话传说'),
        (r'歌|曲|唱|音乐|专辑|乐队|歌手|旋律', '音乐'),
        (r'电影|电视剧|导演|主演|影片', '影视'),
        (r'诗人|诗句|诗词|成语|典故|小说|散文|名著|文学|词牌', '文学'),
        (r'朝代|皇帝|王朝|变法|起义|革命|史前|世纪|古代|近代|民国|年间|元年', '历史'),
        (r'国家|首都|大洲|海洋|山脉|河流|湖泊|岛屿|沙漠|气候|地形|海拔|省|城市|地区', '地理'),
        (r'元素|化学|物理|细胞|生物|人体|金属|气体|星球|行星|光|电|力', '科技'),
        (r'动物|植物|鸟|鱼|兽|花|树|昆虫', '生物'),
        (r'足球|篮球|奥运|比赛|冠军|球员|联赛', '体育'),
    ]
    for pat, name in rules:
        if re.search(pat, q):
            return name
    return '百科'


def main():
    raw = json.load(io.open(SRC, encoding='utf-8'))
    stat = collections.Counter()
    keep = []
    for x in raw:
        q, a = norm(x['q']), norm(x['a'])
        if not stem_ok(q):
            stat['题干不合格'] += 1
            continue
        if not ans_ok(a):
            stat['答案不合格'] += 1
            continue
        keep.append(dict(id='mh-' + str(len(keep) + 1).zfill(4), src='百万英雄',
                         topic=guess_topic(q), stem=q, ans=a, expl='',
                         year='2018', region=''))
        stat['保留'] += 1

    keep = dedupe(keep)
    stat['去重后'] = len(keep)

    json.dump(keep, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('原始 %d 条' % len(raw))
    for k, v in stat.most_common():
        print('  %-8s %d' % (k, v))
    print('\n题材分布:', dict(collections.Counter(x['topic'] for x in keep).most_common()))
    print('\n抽样 12 条:')
    for x in keep[:12]:
        print('  [%s] %s' % (x['topic'], x['stem']))
        print('       -> %s' % x['ans'])


if __name__ == '__main__':
    main()
