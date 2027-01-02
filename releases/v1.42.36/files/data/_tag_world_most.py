# -*- coding: utf-8 -*-
"""给题库里适用于「世界之最」发送的题补打「世界之最」标签（只加不删，2027-01-02）。

三部分来源：
1) 已有的相关标签整批并入：世界第一、太阳系之最、宇宙之最、世界之最反常识、
   江河湖库之最、桥梁之最（这些本来就是一个方向的，之前各挂各的名）。
2) 扫题库（题干含 最/第一/之最 且有 世界/全球/地球 语境）人工挑出的全球之最题：
   世界地理/自然/动物/建筑/天文/人体/工程记录，散落在 topic / facts / 汇总之类 / 家国 / K12 / 百万英雄 / 行测 里。
3) 不含「世界」字样的中外通用之最（人体、太阳系、宇宙、元素、恒星等）。
不并入：中国之最（中国范围，另属主题）、帝王之最（历史人物）、地区性之最、体育文娱类。
"""
import io, json, os, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tag_bank, dedup, pick

TAG = '世界之最'
SRC_TAGS = ['世界第一', '太阳系之最', '宇宙之最', '世界之最反常识', '江河湖库之最', '桥梁之最']

# 人工挑的散题：id -> facet
MANUAL = {}
def add(ids, facet='地理'):
    for i in ids: MANUAL[i] = facet

add(['tp-12080511-03','tp-12080511-06','tp-12080511-19','tp-12080511-21',
     'tp-12080512-01','tp-12080512-02','tp-12080512-03','tp-12080512-11'], '科技')
add(['tp-12080518-12','tp-12080518-01','tp-12080518-05','tp-12080518-09','tp-12080518-10',
     'tp-12080518-11','tp-12080518-13','tp-12080518-17','tp-12080518-18','tp-12080518-20',
     'tp-12080518-23'], '天文')
add(['tp-12120041-%02d' % i for i in (1,2,3,4,6,9,10,11,12,13,14,16,17,20)], '天文')
add(['tp-12052132-%02d' % i for i in range(1, 16)], '人体')
add(['tp-12060331-21','tp-12060331-22'], '人物')
add(['tp-12160138-18'], '人物')
add(['fact-0001','fact-0012','fact-0016','fact-0019','fact-0023','fact-0026','fact-0030',
     'fact-0034','fact-0037','fact-0040','fact-0043','fact-0047','fact-0055','fact-0070',
     'fact-0119','fact-0122','fact-0123','fact-0051'], '地理')
add(['fact-0004'], '天文')
add(['hz-0368','hz-0434','hz-0436','hz-0768','hz-0793','hz-0795','hz-0796','hz-0875',
     'hz-0893','hz-1052','hz-1067','hz-1070','hz-1054','hz-0938'], '地理')
add(['hz-0418','hz-0519','hz-0861'], '人体')
add(['hz-0452'], '天文')
add(['jg-1107','jg-1110','jg-1111','jg-1112','jg-1113','jg-1114','jg-1115','jg-1117',
     'jg-1118','jg-2507','jg-2511','jg-2607','jg-2610','jg-4210','jg-4702'], '地理')
add(['k12-cnh_j028_q2','k12-cnh_j033_q1','k12-cng_j008_q2','k12-cng_j014_q1','k12-cng_j016_q1',
     'k12-cns_p156_q3'], '地理')
add(['k12-cns_p098_q3'], '天文')
add(['k12-cns_p112_q2'], '人体')
add(['mh-0284','mh-0366','mh-1189','mh-0105','mh-0034','mh-0967'], '地理')
add(['mh-0516'], '人物')
add(['mh-0405'], '天文')
add(['xc-4738958','xc-2388189'], '地理')


def main():
    bank = {x['id']: x for x in dedup.load_bank()}
    tags = tag_bank.load_tags()
    plan = {}  # qid -> facet
    # 1) 整批并入
    for q, t in tags.items():
        if not isinstance(t, dict): continue
        if any(k in t for k in SRC_TAGS):
            if q in bank:
                # facet 沿用原题里最贴切的一个（有天文/人体就用，否则地理）
                vals = set(t.values())
                f = '天文' if '天文' in vals else ('人体' if '人体' in vals else '地理')
                plan[q] = f
    # 2) 人工清单
    missing = [q for q in MANUAL if q not in bank]
    for q, f in MANUAL.items():
        if q in bank: plan[q] = f
    todo = {q: f for q, f in plan.items() if not (isinstance(tags.get(q), dict) and TAG in tags[q])}
    print('src tag pools union:', len(plan), 'manual missing:', missing, 'to add:', len(todo))
    # 分类统计
    cnt = collections.Counter()
    for q in todo:
        t = tags.get(q) or {}
        src = bank[q].get('src') or '?'
        cnt[src] += 1
    print('by src:', dict(cnt))
    if '--apply' in sys.argv:
        for q, f in todo.items():
            tag_bank.add_tags(q, {TAG: f})
        tags2 = tag_bank.load_tags()
        ids = [q for q, t in tags2.items() if isinstance(t, dict) and TAG in t]
        by = {x['id']: x for x in dedup.load_bank()}
        pool = pick.pool_filter([by[i] for i in ids if i in by], set(), True)
        print('after: 世界之最 tag total', len(ids), 'pool pass', len(pool))

if __name__ == '__main__':
    main()
