# -*- coding: utf-8 -*-
"""一次性导入：抗战纪念日与日期 15 题（2027-01-01，用户给题干+答案+干扰项），标签：抗战纪念日。

处理结果：新增 12 道；3 道撞库不新增（给存量同考点题补「抗战纪念日」标签）。
  #1 抗战胜利纪念日=9月3日 → 撞 tp-12030412-01 / hz-0228 / jg-3518
  #2 国家公祭日=12月13日 → 撞 hz-0229 / jg-3519
  #7 日本宣布无条件投降=8月15日 → 撞 tp-12060156-18 / hz-0170 / hz-0227 / hz-0845
  #8 密苏里号签署投降书=9月2日 → 存量 k12-cnh_j062_q2 同考点但它的选项超 10 字被抽题过滤挡死，
     用不上，所以 #8 照收；k12 那道也补了标签。

改写 3 题的题干/选项（原文超抽题上限：题干 40 字、选项 10 字）：
  #11 选项「9月2日日本签署投降书」11 字 → 「9月2日签署投降书」；「8月15日日本宣布投降」11 字 → 「8月15日宣布投降」
  #12 题干 50+ 字 → 「抗战胜利纪念日、国家公祭日、烈士纪念日是在哪一年立法确立的？」
  #13 题干 50+ 字 → 「1949年政务院将哪一天定为抗战胜利纪念日，1951年改定为9月3日？」

口径核对：
  2014-02-27 十二届全国人大常委会第七次会议：9月3日为抗战胜利纪念日、12月13日为南京大屠杀死难者国家公祭日；
  2014-08-31 十二届全国人大常委会第十次会议：9月30日为烈士纪念日。
  1949-12-23 政务院《全国年节及纪念日放假办法》曾定 8月15日为抗战胜利纪念日，1951-08-13 政务院通告改为 9月3日。
  1945-08-15 日本宣布无条件投降；1945-09-02 在“密苏里”号签署投降书；1945-09-09 南京受降；1945-08-21 芷江洽降（今井武夫）。
  2025-10-24 十四届全国人大常委会第十八次会议：10月25日为台湾光复纪念日。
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

THEME = '抗战纪念日'
TAGS = {'抗战纪念日': '战争'}

# (题干, 正确答案, [干扰项x3], 解析, 难度A/B)
RAW = [
    ('烈士纪念日是每年的哪一天？', '9月30日',
     ['10月1日', '9月3日', '12月13日'],
     '全国人大常委会2014年决定，将9月30日设为烈士纪念日。', 'A'),
    ('全民族抗战爆发纪念日（七七抗战纪念日）是每年的哪一天？', '7月7日',
     ['9月18日', '8月13日', '12月13日'],
     '1937年7月7日卢沟桥事变（七七事变）标志全民族抗战爆发，7月7日因此被作为全民族抗战爆发纪念日（七七抗战纪念日）。', 'A'),
    ('九一八纪念日是每年的哪一天？', '9月18日',
     ['7月7日', '8月13日', '9月3日'],
     '1931年9月18日九一八事变爆发，是中国人民抗日战争的起点；每年9月18日，多地鸣响防空警报以示纪念。', 'A'),
    ('台湾光复纪念日是每年的哪一天？', '10月25日',
     ['9月3日', '8月15日', '12月13日'],
     '1945年10月25日中国战区台湾省受降仪式在台北举行，台湾光复；2025年全国人大常委会通过决定，将10月25日确定为台湾光复纪念日。', 'A'),
    ('日本政府代表在“密苏里”号军舰上签署投降书是在哪一天？', '9月2日',
     ['8月15日', '9月3日', '9月9日'],
     '1945年9月2日，日本政府代表在东京湾美国“密苏里”号军舰上签署投降书，第二次世界大战正式结束。', 'A'),
    ('中国战区日军投降签字仪式（南京受降）是在哪一天？', '9月9日',
     ['8月15日', '9月2日', '9月3日'],
     '1945年9月9日，中国战区日军投降签字仪式在南京举行，侵华日军总司令冈村宁次在投降书上签字。', 'A'),
    ('日军洽降（商定投降细节）是在哪一天？', '8月21日',
     ['8月15日', '9月2日', '9月9日'],
     '1945年8月21日，日军洽降代表今井武夫飞抵湖南芷江洽降，商定日军投降的具体事宜。', 'A'),
    ('9月3日被确定为抗战胜利纪念日，直接依据是哪一天的事件？', '9月2日签署投降书',
     ['8月15日宣布投降', '9月9日南京受降', '8月21日芷江洽降'],
     '1945年9月2日，日本政府代表在东京湾“密苏里”号军舰上签署投降书，次日9月3日被定为抗战胜利纪念日。', 'B'),
    ('抗战胜利纪念日、国家公祭日、烈士纪念日是在哪一年立法确立的？', '2014年',
     ['1999年', '2005年', '2015年'],
     '2014年，全国人大常委会先后立法设立这三个纪念日。', 'B'),
    ('1949年政务院将哪一天定为抗战胜利纪念日，1951年改定为9月3日？', '8月15日',
     ['9月2日', '9月9日', '8月21日'],
     '政务院1949年曾定8月15日为抗战胜利纪念日，1951年改定为9月3日。', 'B'),
    ('台湾光复纪念日以法律形式设立是在哪一年？', '2025年',
     ['2014年', '1999年', '2005年'],
     '2025年10月24日全国人大常委会通过决定，将10月25日设为台湾光复纪念日。', 'B'),
    ('芷江洽降的日军代表是谁？', '今井武夫',
     ['冈村宁次', '梅津美治郎', '重光葵'],
     '1945年8月21日，侵华日军总参谋副长今井武夫到湖南芷江洽降；冈村宁次是侵华日军总司令，梅津美治郎、重光葵在“密苏里”号上签署投降书。', 'B'),
]

# 撞库的 4 题 → 存量同考点题，补「抗战纪念日」标签（只加不删）
TAG_EXISTING = {
    'tp-12030412-01': '#1 抗战胜利纪念日=9月3日',
    'hz-0228': '#1 中国抗战胜利纪念日=9月3日',
    'jg-3518': '#1 抗日战争胜利纪念日=九月三日',
    'hz-0229': '#2 南京大屠杀死难者国家公祭日=12月13日',
    'jg-3519': '#2 国家公祭日=十二月十三日',
    'tp-12060156-18': '#7 日本宣布无条件投降=8月15日',
    'hz-0170': '#7 日本宣布无条件投降=1945年8月15日',
    'hz-0227': '#7 日本宣布无条件投降的时间=1945年8月15日',
    'hz-0845': '#7 日本宣布无条件投降=8月15日',
    'k12-cnh_j062_q2': '#8 日本正式签署投降书=1945年9月2日',
}


def check_only():
    idx = dedup.build_index(dedup.load_bank())
    bad = 0
    for i, (stem, ans, opts, expl, lv) in enumerate(RAW, 1):
        ok = (8 <= len(stem) <= pick.MAX_STEM and len(ans) <= pick.MAX_OPT
              and len(opts) == 3 and len(set(opts)) == 3 and ans not in opts
              and all(len(o) <= pick.MAX_OPT for o in opts) and len(expl) >= 12)
        hit = dedup.find(idx, stem, limit=1)
        sc = hit[0][3] if hit else 0
        flag = '' if (ok and sc < 0.72) else '  <<<'
        if flag:
            bad += 1
        print('%2d %s stem=%d maxopt=%d sim=%.2f %s%s' % (
            i, 'OK' if ok else 'BAD', len(stem),
            max([len(ans)] + [len(o) for o in opts]), sc,
            (hit[0][1][:26] if hit else ''), flag))
    print('bad', bad)


def main():
    rng = random.Random(20270101)
    bank_file = os.path.join(HERE, 'topic-unified.json')
    before = len(json.load(open(bank_file, encoding='utf-8')))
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
            # 字面像而已：烈士纪念日 vs 慰安妇纪念日（同模板不算撞库），照收
            print('  字面提示 sim=%.2f %s | %s' % (hit[0][3], hit[0][1][:26], stem[:26]))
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

    print('== 存量题补「抗战纪念日」标签 ==')
    for qid, why in TAG_EXISTING.items():
        b = tag_bank.load_tags().get(qid)
        ok = tag_bank.add_tags(qid, TAGS)
        print('  %s %-16s %-40s | %s -> %s' % ('+' if ok else '=', qid, why, b, tag_bank.load_tags().get(qid)))
    print('库总数 %d -> %d' % (before, len(bank)))

    # 验证：按标签「抗战纪念日」能筛出多少道、能否过抽题过滤
    tags = tag_bank.load_tags()
    ids = [qid for qid, t in tags.items() if isinstance(t, dict) and '抗战纪念日' in t]
    by_id = {x['id']: x for x in bank}
    pool = pick.pool_filter([by_id[i] for i in ids if i in by_id], set(), True)
    print('标签「抗战纪念日」题数 %d，过抽题过滤后 %d 道' % (len(ids), len(pool)))
    for x in pool:
        print('   [%s] %s' % (x.get('level'), x.get('stem')))


if __name__ == '__main__':
    if '--check' in sys.argv:
        check_only()
    else:
        main()
