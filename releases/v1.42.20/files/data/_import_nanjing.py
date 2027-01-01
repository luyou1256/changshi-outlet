# -*- coding: utf-8 -*-
"""一次性导入：南京大屠杀 30 题（2026-12-27，用户给题干+答案+干扰项），标签：南京大屠杀。

库里原有 80 道带「南京大屠杀」标签的题（专题 59 + 合集 17 + 家国 3 + K12 1），
这批 30 题里 20 道与存量同题/同事实（都不新增，存量本来就有「南京大屠杀」标签）：
  1 开始日期 1937-12-13 → jg-5101 / hz-0004 / tp-12042020-03
  2 发生在哪次战争 → tp-12042008-01 同题
  3 遇难人数通常认定 30 万以上 → tp-12042020-01
  4 国家公祭日 12 月 13 日 → jg-3519 / hz-0229
  5 公祭日设立于 2014 年 → hz-0242
  6 纪念馆建在江东门遗址 → tp-12042001-06
  7 安全区国际委员会主席 拉贝 → tp-12042020-07
  8 拉贝是德国人 → tp-12042020-06
  9 马吉拍摄影像 → tp-12042001-02 / tp-12042002-10
  10 魏特琳 → tp-12042002-08
  11 威尔逊医生 → tp-12042001-03
  12 松井石根被远东法庭判绞刑 → tp-12042001-16
  14 草鞋峡 → tp-12042001-10
  15 燕子矶 → tp-12042008-03
  16 中山码头 → tp-12042020-12（改过题干后）
  17 李秀英 → tp-12042002-07
  18 向井敏明+野田毅 → hz-0251 / tp-12042001-05
  21 持续约六周 → hz-0002 / tp-12042020-02
  22 安全区面积 3.86 平方公里 → tp-12042008-04 同题
  23 安全区庇护 25 万人 → hz-0261

新增 10 道（用户第 13、19、20、24、25、26、27、28、29、30 题）：
  13 谷寿夫（第6师团师团长）
  19 远东国际军事法庭认定 20 万人以上
  20 南京审判战犯军事法庭认定 30 万人以上
  24 南京审判：集体屠杀 19 万余人（原题选项「集体19万余，零星15万余」超 10 字，拆成只问集体数，零星写解析）
  25 两法庭口径差异原因（原答案「统计范围与证据口径不同」11 字超限 → 「统计范围与口径不同」）
  26 草鞋峡约 5.7 万余人
  27 中山码头 1 万人以上
  28 截至 2025 年 12 月在册在世幸存者 24 人（新华社 2025-12-13，题干带日期锚点）
  29 马吉影像约 105 分钟
  30 拉贝住宅收容 600 多位难民

顺带修 4 道存量题的硬伤（与新题不冲突）：
  tp-12042020-12 原题「城东的集体屠杀地点→中山码头」把下关写成城东，解析同错 →
    改成「下关铁路轮渡码头附近屠杀约3000人的地点→煤炭港」（纪念馆 2026-01 文）；
    中山码头留给新题（1 万人以上）。
  tp-12042020-11 原题「城南→汉中门」，汉中门在城西 → 改「城西」。
  tp-12042008-03 原题「城北长江边→燕子矶」，中山码头也在城北江边、有歧义 →
    改「城北观音门外长江边」（燕子矶所在地）。
  tp-12042002-07 原题「李秀英在南京保卫战中遭遇了什么」→ 李秀英是 12 月 19 日（南京沦陷后）
    反抗强暴被刺 37 刀，不是南京保卫战期间 → 改「南京大屠杀幸存者李秀英当年遭遇了什么？」

标签：南京大屠杀（facet 战争，与 731 / 日军罪行 一致）。src = 南京大屠杀专题。
核过的事实（纪念馆官网 / 新华社 / 求是网）：
  谷寿夫第 6 师团；东京审判认定 20 万人以上、南京审判认定集体 19 万余 + 零星 15 万余 = 30 万以上；
  草鞋峡 5.7 万余人（1937-12-18）；中山码头 1 万人以上；煤炭港约 3000 人；
  拉贝小粉桥 1 号住宅保护 600 多位难民；马吉 16 毫米摄影机拍 4 盘、约 105 分钟；
  截至 2025 年 12 月登记在册在世幸存者 24 人；安全区 3.86 平方公里、25 万余人。
"""
from __future__ import annotations

import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import dedup
import make_topic
import pick
import tag_bank

THEME = '南京大屠杀'
TAGS = {'南京大屠杀': '战争'}

RAW = [
    ('南京大屠杀主犯之一、日军第6师团师团长是谁？', '谷寿夫',
     ['松井石根', '山田乙三', '冈村宁次'],
     '谷寿夫是侵华日军第6师团师团长，率部参与南京大屠杀，战后被引渡到南京受审，1947年被判处死刑。', 'A'),
    ('远东国际军事法庭对南京大屠杀遇难人数的认定是？', '20万人以上',
     ['10万人以上', '30万人以上', '50万人以上'],
     '远东国际军事法庭（东京审判）认定，日军在南京杀害的中国平民和被俘军人达20万人以上。', 'B'),
    ('南京审判战犯军事法庭认定的遇难同胞人数是？', '30万人以上',
     ['10万人以上', '20万人以上', '50万人以上'],
     '南京审判战犯军事法庭认定，遇难同胞总数在30万人以上，这也是通常引用的遇难人数。', 'A'),
    ('南京审判战犯军事法庭认定，集体屠杀的遇难者约多少人？', '19万余人',
     ['15万余人', '10万余人', '25万余人'],
     '南京审判战犯军事法庭把遇难者分为集体屠杀19万余人、零星屠杀15万余人，合计30万人以上。', 'C'),
    ('远东法庭与南京审判认定的遇难人数不同，主因是？', '统计范围与口径不同',
     ['死亡原因不同', '遇难者国籍不同', '屠杀地点不同'],
     '两个法庭统计范围和取证口径不同：东京审判认定20万人以上，南京审判按集体和零星屠杀合计认定30万人以上。', 'C'),
    ('南京草鞋峡集体屠杀的遇难者约有多少人？', '5.7万余人',
     ['5000余人', '1万余人', '19万余人'],
     '1937年12月18日，日军在幕府山下的草鞋峡屠杀被囚禁的难民和战俘5.7万余人，并纵火焚尸。', 'C'),
    ('南京中山码头集体屠杀的遇难者约有多少人？', '1万人以上',
     ['3000余人', '5万余人', '19万余人'],
     '日军从安全区搜捕青壮年押至下关中山码头集体屠杀，遇难者达1万人以上。', 'B'),
    ('截至2025年12月，在册在世的南京大屠杀幸存者还剩多少人？', '24人',
     ['54人', '100余人', '300余人'],
     '据新华社2025年12月报道，截至2025年12月，登记在册在世的南京大屠杀幸存者仅剩24人。', 'B'),
    ('约翰·马吉拍摄的南京大屠杀动态影像总时长约多少？', '105分钟',
     ['30分钟', '60分钟', '200分钟'],
     '美国牧师约翰·马吉用16毫米摄影机秘密拍摄了约105分钟动态影像，是留存至今唯一的相关动态画面。', 'C'),
    ('南京大屠杀期间，拉贝在其住宅中收容了多少难民？', '600多位',
     ['60多位', '6000多位', '1万多位'],
     '拉贝在南京小粉桥1号的住宅内收容保护了600多位中国难民，这里也是安全区难民收容所之一。', 'B'),
]

# 修存量题硬伤（old 用来定位，必须恰好命中）
FIXES = [
    {
        'id': 'tp-12042020-12',
        'old_stem': '南京大屠杀期间日军在南京城东的集体屠杀地点是哪里？',
        'new_stem': '日军在下关铁路轮渡码头附近屠杀约3000人的地点是？',
        'new_expl': '煤炭港位于下关铁路轮渡码头附近，日军在此屠杀中国军民约3000人，并将尸体推入江中。',
        'new_quote': '煤炭港位于下关铁路轮渡码头附近，日军在这里屠杀中国军民约3000人。',
        'new_ans': 'C',
    },
    {
        'id': 'tp-12042020-11',
        'old_stem': '南京大屠杀期间日军在南京城南的集体屠杀地点是哪里？',
        'new_stem': '南京大屠杀期间日军在南京城西的集体屠杀地点是哪里？',
        'new_expl': '汉中门位于南京城西，日军曾在汉中门外集体屠杀被俘军民数千人。',
        'new_quote': '1937年12月日军在汉中门外集体屠杀被俘军民数千人。',
    },
    {
        'id': 'tp-12042008-03',
        'old_stem': '南京城北长江边的集体屠杀地点是哪里？',
        'new_stem': '位于南京城北观音门外长江边的集体屠杀地点是？',
        'new_expl': '燕子矶位于南京城北观音门外长江边，是侵华日军南京大屠杀的集体屠杀地点之一。',
        'new_quote': '燕子矶位于南京城北观音门外长江边，是日军集体屠杀地点之一。',
    },
    {
        'id': 'tp-12042002-07',
        'old_stem': '南京大屠杀幸存者李秀英在南京保卫战中遭遇了什么？',
        'new_stem': '南京大屠杀幸存者李秀英当年遭遇了什么？',
        'new_expl': '1937年12月，李秀英反抗日本兵强暴，身中三十七刀后幸存，后来出庭作证控诉日军暴行。',
        'new_quote': '李秀英在南京大屠杀期间反抗日军暴行，身中三十七刀后幸存。',
    },
]


def check_only():
    idx = dedup.build_index(dedup.load_bank())
    bank = {x['id']: x for x in dedup.load_bank()}
    bad = 0
    for i, (stem, ans, opts, expl, lv) in enumerate(RAW, 1):
        ok = (8 <= len(stem) <= pick.MAX_STEM and len(ans) <= pick.MAX_OPT
              and len(opts) == 3 and len(set(opts)) == 3 and ans not in opts
              and all(len(o) <= pick.MAX_OPT for o in opts) and len(expl) >= 12)
        hit = dedup.find(idx, stem, limit=2)
        sc = hit[0][3] if hit else 0
        flag = '' if (ok and sc < 0.72) else '  <<<'
        if flag:
            bad += 1
        print('%2d %s stem=%d maxopt=%d sim=%.2f %s%s' % (
            i, 'OK' if ok else 'BAD', len(stem),
            max([len(ans)] + [len(o) for o in opts]), sc,
            (hit[0][1][:26] if hit else ''), flag))
    print('bad', bad)
    print('--- 存量修正项')
    for f in FIXES:
        x = bank.get(f['id'])
        assert x, f['id']
        cur = x['stem']
        assert cur in (f['old_stem'], f['new_stem']), (f['id'], cur)
        L = len(f['new_stem'])
        print('%s | %s -> %s | stem=%d %s' % (f['id'], cur[:20], f['new_stem'], L,
                                             'OK' if 8 <= L <= pick.MAX_STEM else '<<< TOO LONG'))


def main():
    rng = random.Random(20261227)
    bank_file = os.path.join(HERE, 'topic-unified.json')
    idx = dedup.build_index(dedup.load_bank())
    out = []
    for stem, ans, opts, expl, lv in RAW:
        assert 8 <= len(stem) <= pick.MAX_STEM, (len(stem), stem)
        assert len(ans) <= pick.MAX_OPT, (len(ans), ans)
        assert len(opts) == 3 and len(set(opts)) == 3 and ans not in opts, (stem, opts)
        for o in opts:
            assert len(o) <= pick.MAX_OPT, (len(o), o)
        assert len(expl) >= 12, expl
        hit = dedup.find(idx, stem, limit=1)
        if hit and hit[0][3] >= 0.72:
            print('  撞库？sim=%.2f %s | %s' % (hit[0][3], hit[0][1][:26], stem[:26]))
            continue
        four = list(opts) + [ans]
        rng.shuffle(four)
        out.append({
            'stem': stem, 'opts': four, 'ans': 'ABCD'[four.index(ans)],
            'expl': expl, 'quote': expl, 'fact': expl,
            'level': lv, 'band': 'easy' if lv == 'A' else 'mid', 'slot': None,
            'type': '历史', 'point': stem,
        })
    n = make_topic.save_to_bank(THEME, out, 'topic')
    print('DONE 新增 %d 道（候选 %d）' % (n, len(out)))

    bank = json.load(open(bank_file, encoding='utf-8'))
    stems = {q['stem'] for q in out}
    tagged = 0
    for x in bank:
        if x.get('stem') in stems and (x.get('src') or '') == '%s专题' % THEME:
            tag_bank.set_tags(x['id'], TAGS)
            tagged += 1
    print('新题打标签 %d 道：%s' % (tagged, TAGS))

    fixed = 0
    for f in FIXES:
        for x in bank:
            if x.get('id') != f['id']:
                continue
            assert x.get('stem') in (f['old_stem'], f['new_stem']), (f['id'], x.get('stem'))
            x['stem'] = f['new_stem']
            x['expl'] = f['new_expl']
            if isinstance(x.get('evidence'), dict):
                x['evidence']['quote'] = f['new_quote']
            if f.get('new_ans'):
                x['ans'] = f['new_ans']
                assert x['opts']['ABCD'.index(x['ans'])]['v'] == '煤炭港'
            fixed += 1
            print('已修', x['id'], '|', x['stem'], '| 答', x['ans'], '|', x['expl'][:40])
    assert fixed == len(FIXES), fixed
    json.dump(bank, open(bank_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('库总数 %d' % len(bank))


if __name__ == '__main__':
    if '--check' in sys.argv:
        check_only()
    else:
        main()
