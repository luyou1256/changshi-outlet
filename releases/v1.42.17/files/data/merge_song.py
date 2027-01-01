# -*- coding: utf-8 -*-
"""合并两个歌曲来源，生成歌曲四选一题。

来源一：香港十大中文金曲（维基抓的，白名单 73 首）
来源二：人工整理的国语经典 78 首
合并后按歌名去重；**同名不同歌手的直接不出「原唱」题**——
「问《朋友》的原唱是谁」同时有周华健和臧天朔，这种题一定会被骂。
"""
import io
import os
import json
import random
import collections
import song_gen

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'song-unified.json')
CN = os.path.join(HERE, 'song-cn.json')

# 原唱有争议的（翻唱版比原唱更出名），不出「原唱」题
RISK = set(song_gen.COVER_RISK)


def load_all():
    items = []
    for x in song_gen.load():
        items.append(dict(song=x['song'], singer=x['singer'], year=x['year'], src='金曲'))
    if os.path.exists(CN):
        for x in json.load(io.open(CN, encoding='utf-8')):
            items.append(dict(song=x['song'], singer=x['singer'],
                              year=x.get('year') or 0, src='国语'))

    # 同名检查：同一歌名挂在不同歌手名下，说明有重名，不能问原唱
    by_title = collections.defaultdict(set)
    for x in items:
        by_title[x['song']].add(x['singer'])
    dup = {k for k, v in by_title.items() if len(v) > 1}

    seen, uniq = set(), []
    for x in items:
        if x['song'] in seen:
            continue
        seen.add(x['song'])
        x['ambiguous'] = x['song'] in dup or x['song'] in RISK
        uniq.append(x)
    return uniq, dup


class Gen:
    def __init__(self, items, seed=0):
        self.rng = random.Random(seed)
        self.items = items
        self.singers = list(dict.fromkeys(x['singer'] for x in items))
        self.n = 0

    def _mk(self, stem, ans, distract, expl, diff=1):
        opts = list(distract) + [ans]
        self.rng.shuffle(opts)
        self.n += 1
        return dict(id='song-%04d' % self.n, t='opt', topic='音乐', stem=stem,
                    opts=opts, ans='ABCD'[opts.index(ans)], expl=expl, diff=diff)

    def _others(self, x, k=3):
        near = [y['singer'] for y in self.items
                if abs((y['year'] or 0) - (x['year'] or 0)) <= 6 and y['singer'] != x['singer']]
        near = list(dict.fromkeys(near))
        if len(near) < k:
            near = [s for s in self.singers if s != x['singer']]
        return self.rng.sample(near, k) if len(near) >= k else None

    def original_singer(self, x):
        if x['ambiguous']:
            return None
        ds = self._others(x)
        if not ds:
            return None
        stem = '歌曲《%s》的原唱是谁？' % x['song']
        year = ('，是 %d 年前后的热门曲目' % x['year']) if x.get('year') else '，是传唱度很高的经典曲目'
        return self._mk(stem, x['singer'], ds,
                        '《%s》由 %s 原唱%s。' % (x['song'], x['singer'], year))

    def singer_songs(self, singer):
        mine = [x for x in self.items if x['singer'] == singer and not x['ambiguous']]
        others = [x for x in self.items if x['singer'] != singer and not x['ambiguous']]
        if not mine or len(others) < 3:
            return None
        pick = self.rng.choice(mine)
        ds = [x['song'] for x in self.rng.sample(others, 3)]
        stem = '以下哪首歌是%s原唱的？' % singer
        return self._mk(stem, pick['song'], ds,
                        '《%s》是 %s 的代表作之一，传唱度很高。' % (pick['song'], singer), diff=2)


def main():
    items, dup = load_all()
    if dup:
        print('同名不同歌手（已跳过原唱题）:', '、'.join(sorted(dup)))
    print('合并去重后 %d 首' % len(items))

    g = Gen(items, seed=7)
    out = []
    for x in items:
        a = g.original_singer(x)
        if a:
            out.append(a)
    for s in dict.fromkeys(x['singer'] for x in items):
        b = g.singer_songs(s)
        if b:
            out.append(b)

    # 同一个歌手可能被问多次，题干一样的只留一道
    seen, uniq = set(), []
    for q in out:
        if q['stem'] in seen:
            continue
        seen.add(q['stem'])
        uniq.append(q)

    rows = [dict(id=q['id'], src='歌曲', mod='音乐', topic='音乐', stem=q['stem'],
                 opts=[{'k': 'ABCD'[j], 'v': v} for j, v in enumerate(q['opts'])],
                 ans=q['ans'], expl=q['expl'], neg=False, year='', region='',
                 diff=q['diff']) for q in uniq]
    json.dump(rows, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('题目 %d 道 → %s' % (len(rows), OUT))
    for r in rows[:3]:
        print('  ', r['stem'][:32], '|', ' '.join(o['v'] for o in r['opts']), '=>', r['ans'])


if __name__ == '__main__':
    main()
