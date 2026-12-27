# -*- coding: utf-8 -*-
"""给《百万英雄》这种「题干 + 唯一答案」的题补三个干扰项，变成四选一。

思路：干扰项不从模型编，而是**从同题材的其他题答案里取**。
「地壳中含量最多的金属元素」的干扰项就该是别的元素，不该是「科比」。
同题材 + 同长度 + 不在题干里出现，三条一起管，出来的选项才不露馅。
"""
import io
import os
import re
import json
import random
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, 'mh-bank.json')


def shape(a):
    """答案的形态：年份 / 数字 / 短词（实体）/ 长词（句子，不能当选项）。"""
    if re.fullmatch(r'\d{3,4}年?', a):
        return 'year'
    if re.fullmatch(r'[\d.]+', a):
        return 'num'
    if re.search(r'\d', a):
        return 'mixed'
    if len(a) > 10:
        return 'long'
    return 'word'


def build_pools(items):
    pools = collections.defaultdict(list)
    for x in items:
        s = shape(x['ans'])
        if s in ('long', 'mixed'):
            continue
        pools[(x['topic'], s)].append(x['ans'])
    return pools


def pick_distractors(q, pools, allp, rng, k=3):
    s = shape(q['ans'])
    cand = [a for a in pools.get((q['topic'], s), []) if a != q['ans']]
    # 同题材不够就退到全局同形态
    if len(cand) < 6:
        cand = [a for a in allp.get(s, []) if a != q['ans']]
    alen = len(q['ans'])
    # 长度接近、不能出现在题干里、不能互相重复
    good = [a for a in cand
            if abs(len(a) - alen) <= 2 and a not in q['stem']]
    seen, out = set(), []
    rng.shuffle(good)
    for a in good:
        if a in seen:
            continue
        seen.add(a)
        out.append(a)
        if len(out) == k:
            break
    return out if len(out) == k else None


def make(n=40, seed=1, topic=None):
    items = json.load(io.open(BANK, encoding='utf-8'))
    pools = build_pools(items)
    allp = collections.defaultdict(list)
    for (_, s), v in pools.items():
        allp[s].extend(v)

    rng = random.Random(seed)
    src = [x for x in items if topic is None or x['topic'] == topic]
    rng.shuffle(src)

    out = []
    for q in src:
        if shape(q['ans']) in ('long', 'mixed'):
            continue
        ds = pick_distractors(q, pools, allp, rng)
        if not ds:
            continue
        opts = ds + [q['ans']]
        rng.shuffle(opts)
        out.append(dict(id=q['id'], t='opt', topic=q['topic'], stem=q['stem'],
                        opts=opts, ans='ABCD'[opts.index(q['ans'])],
                        expl=q.get('expl') or '', diff=1,
                        _src='百万英雄'))
        if len(out) >= n:
            break
    return out


if __name__ == '__main__':
    items = make(26)
    for i, x in enumerate(items, 1):
        print('%2d. [%s] %s' % (i, x['topic'], x['stem']))
        print('    ' + '  '.join('%s.%s' % (k, v) for k, v in zip('ABCD', x['opts'])))
        print('    答案 %s' % x['ans'])
    json.dump(items, io.open(os.path.join(HERE, 'mh-sample.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('\n-> mh-sample.json')
