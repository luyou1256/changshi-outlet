# -*- coding: utf-8 -*-
"""把家国小百科的题 + 造好的干扰项合成 unified 结构，接进 pick.py 的选题池。

选题逻辑一行都不用改：pick.load() 会顺着读 jiaguo-unified.json，
题材名沿用 地理 / 历史 / 国情 / 文化 四个，跟 CAT_MAP 对得上就能按类出片。
"""
import io
import os
import re
import json

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, 'jiaguo-bank.json')
CACHE = os.path.join(HERE, 'jiaguo-opts.json')
OUT = os.path.join(HERE, 'jiaguo-unified.json')


# 有争议的题补限定语，改完就唯一了（用户 2026-11-22 口径：争议可以出，但要严谨）
TIGHTEN = {
    '我国面积最大的省级行政区是？': '我国陆地面积最大的省级行政区是？',
    '我国少数民族最多的省份是？': '我国少数民族种类最多的省份是？',
}


def main():
    items = json.load(io.open(BANK, encoding='utf-8'))
    cache = {}
    if os.path.exists(CACHE):
        cache = json.load(io.open(CACHE, encoding='utf-8'))

    out, skip = [], 0
    for x in items:
        c = cache.get(x['id'])
        if not c:
            skip += 1
            continue
        opts = [o.strip() for o in c.get('opts') or []]
        expl = (c.get('expl') or '').strip()
        if len(opts) != 3 or len(set(opts)) != 3:
            skip += 1
            continue
        if x['ans'] in opts or not expl:
            skip += 1
            continue
        allopts = [x['ans']] + opts
        out.append(dict(
            id=x['id'], src='家国', mod='视频题库', topic=x['topic'], stem=x['stem'],
            opts=[{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(allopts)],
            ans='ABCD'[allopts.index(x['ans'])], expl=expl,
            neg=False, year='', region='',
        ))

    # 「面积最大的省级行政区」有争议：算陆地是新疆，算管辖海域是海南。
    # 补上「陆地」两个字，题就站得住了；海域那道题题库里另有
    hit = 0
    for x in out:
        if x['stem'] in TIGHTEN:
            x['stem'] = TIGHTEN[x['stem']]
            hit += 1
    assert hit == len(TIGHTEN), '限定语只改到 %d 条' % hit

    json.dump(out, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('可用 %d 道，缺干扰项 %d 道 → %s' % (len(out), skip, os.path.basename(OUT)))
    import collections
    print('题材', dict(collections.Counter(x['topic'] for x in out).most_common()))
    for x in out[:5]:
        print('  [%s] %s' % (x['topic'], x['stem']))
        print('     ' + ' | '.join('%s.%s' % (o['k'], o['v']) for o in x['opts']) + ' => ' + x['ans'])


if __name__ == '__main__':
    main()
