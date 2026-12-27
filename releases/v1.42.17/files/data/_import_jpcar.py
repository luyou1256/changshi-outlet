# -*- coding: utf-8 -*-
"""一次性导入：日本汽车 30 题（2026-12-21，用户给题干+答案+干扰项）。

走 make_topic.save_to_bank 入 topic-unified.json（src=日本汽车专题），
标签统一打「日本汽车」（facet 取合法值「科技」，别写成「其他」）。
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

THEME = '日本汽车'

# (题干, 正确答案, [干扰项x3], 解析, 难度A/B)
RAW = [
    ('2025年全球销量最高的日本车企是？', '丰田', ['本田', '日产', '铃木'],
     '2025年丰田全球销量超过1000万辆，居日本车企之首。', 'A'),
    ('丰田连续多少年位居全球单一车企销量第一（截至2025年）？', '6年', ['3年', '10年', '15年'],
     '丰田从2020年起连续6年位居全球单一车企销量第一。', 'B'),
    ('全球汽车史上累计销量最高的车系是？', '丰田卡罗拉', ['大众高尔夫', '福特F系列', '本田思域'],
     '卡罗拉全球累计销量超过5000万辆，是销量最高的车系。', 'A'),
    ('卡罗拉自1966年诞生以来累计销量已突破多少万辆？', '5700万', ['3000万', '4000万', '5000万'],
     '卡罗拉自1966年诞生以来，全球累计销量已突破5700万辆。', 'B'),
    ('日本汽车年产量首次突破1000万辆、跃居世界第一是哪一年？', '1980年', ['1970年', '1975年', '1990年'],
     '1980年日本汽车产量达1104万辆，首次超过美国居世界第一。', 'A'),
    ('日本本土汽车产量的历史峰值出现在哪一年？', '1990年', ['1980年', '1985年', '1995年'],
     '1990年日本本土汽车产量达到历史峰值，此后逐步回落。', 'B'),
    ('1990年日本本土汽车产量峰值约为多少万辆？', '1349万', ['1000万', '1104万', '1500万'],
     '1990年日本本土汽车产量约1349万辆，为历史最高纪录。', 'B'),
    ('2025年日本八大车企中，全球销量排名第二的是？', '本田', ['日产', '铃木', '马自达'],
     '2025年本田全球销量在日本八大车企中仅次于丰田，排名第二。', 'A'),
    ('全球第一款量产三元催化系统搭载于哪款车型？', '丰田皇冠', ['本田雅阁', '日产Skyline', '马自达RX-7'],
     '1977年丰田在皇冠车型上率先量产搭载三元催化系统。', 'B'),
    ('三元催化系统实现量产是在哪一年？', '1977年', ['1970年', '1974年', '1981年'],
     '丰田于1977年在皇冠车型上实现三元催化系统量产。', 'B'),
    ('全球首个量产电动助力转向系统（EPS）由哪家日本车企率先搭载？', '铃木',
     ['丰田', '本田', '日产'],
     '铃木率先将电动助力转向系统投入量产，是日本首例。', 'B'),
    ('铃木首次将EPS搭载于哪款轻型车？', 'Cervo', ['Alto', 'Wagon R', 'Jimny'],
     '铃木在Cervo轻型车上首次搭载量产电动助力转向系统。', 'B'),
    ('全球首个量产CVT无级变速器的日本车企是？', '斯巴鲁', ['丰田', '本田', '日产'],
     '1987年斯巴鲁推出世界首款量产电控CVT无级变速器。', 'B'),
    ('斯巴鲁量产CVT是在哪一年？', '1987年', ['1975年', '1980年', '1995年'],
     '斯巴鲁于1987年在Justy车型上量产搭载CVT无级变速器。', 'B'),
    ('全球首款量产燃料电池乘用车是？', '本田FCX', ['丰田Mirai', '日产Leaf', '现代ix35'],
     '2002年本田FCX成为全球首款量产燃料电池乘用车。', 'A'),
    ('全球首个在量产车上实现可调减震器的车型是？', '日产Skyline', ['丰田皇冠', '本田NSX', '马自达RX-7'],
     '日产Skyline率先在量产车上搭载可调减震器。', 'B'),
    ('本田CVCC发动机率先通过了哪项严苛的美国排放法规？', '马斯基法',
     ['清洁空气法', '加州零排放法规', '欧I标准'],
     '本田CVCC发动机率先通过美国马斯基法排放标准认证。', 'B'),
    ('日本车企中，首个在美建立海外工厂的是？', '本田', ['丰田', '日产', '铃木'],
     '1982年本田在美建厂，是首家在美设厂的日本车企。', 'A'),
    ('日本首款公认的最高时速达到220km/h的跑车是？', '丰田2000GT', ['日产GT-R', '本田NSX', '马自达Cosmo'],
     '丰田2000GT最高时速达220公里，是日本首款达此速度的跑车。', 'A'),
    ('丰田2000GT诞生于哪一年？', '1967年', ['1963年', '1970年', '1975年'],
     '丰田2000GT于1967年上市，是日本经典跑车代表作。', 'B'),
    ('初代日产Skyline GT-R（“Hakosuka”）的最高时速约为？', '200km/h', ['160km/h', '240km/h', '180km/h'],
     '初代Skyline GT-R（Hakosuka）最高时速约200公里。', 'B'),
    ('本田NSX（第一代）公布的实测最高时速约为？', '266km/h', ['240km/h', '280km/h', '250km/h'],
     '第一代本田NSX实测最高时速约266公里。', 'B'),
    ('日产Z32 Fairlady Z的实测最高时速约为？', '256.8km/h', ['240km/h', '270km/h', '230km/h'],
     '日产Z32 Fairlady Z实测最高时速约256.8公里。', 'B'),
    ('三菱GTO Twin Turbo的实测最高时速约为？', '253.2km/h', ['240km/h', '265km/h', '230km/h'],
     '三菱GTO Twin Turbo实测最高时速约253.2公里。', 'B'),
    ('日本K-car（轻型汽车）的法定发动机排量上限是多少？', '660cc', ['500cc', '800cc', '1000cc'],
     '日本K-car法定发动机排量上限为660毫升。', 'A'),
    ('2025年度日本新车销量冠军（含所有类别）是哪款车？', '本田N-BOX', ['丰田卡罗拉', '铃木Wagon R', '大发Tanto'],
     '2025年度本田N-BOX销量居日本新车市场第一。', 'A'),
    ('本田N-BOX系列累计销量突破300万辆用了多长时间？', '14年4个月', ['8年', '20年', '25年'],
     '本田N-BOX上市14年4个月累计销量突破300万辆。', 'B'),
    ('本田N-BOX在K-car细分市场连续多少年销量第一（截至2025年度）？', '11年', ['5年', '8年', '15年'],
     '截至2025年度，本田N-BOX连续11年位居K-car销量首位。', 'B'),
    ('铃木Wagon R全球累计销量已超过多少万辆？', '500万', ['300万', '400万', '600万'],
     '铃木Wagon R全球累计销量已超过500万辆。', 'B'),
    ('日本首款轻型汽车（K-car）出现在哪一年？', '1949年', ['1955年', '1960年', '1945年'],
     '1949年日本出现首款轻型汽车，K-car由此逐步发展。', 'A'),
]

TAGS = {'日本汽车': '科技'}


def main():
    rng = random.Random()
    unknown = []
    bank = dedup.load_bank()
    index = dedup.build_index(bank)
    out = []
    for stem, ans, opts, expl, lv in RAW:
        assert 8 <= len(stem) <= pick.MAX_STEM, (len(stem), stem)
        assert len(ans) <= pick.MAX_OPT, (len(ans), ans)
        assert len(opts) == 3 and len(set(opts)) == 3 and ans not in opts, (stem, opts)
        for o in opts:
            assert len(o) <= pick.MAX_OPT, (len(o), o)
        assert len(expl) >= 12, expl
        hit = dedup.find(index, stem, limit=1)
        if hit and hit[0][3] >= 0.72:
            unknown.append((stem, hit[0][3]))
        four = list(opts) + [ans]
        rng.shuffle(four)
        out.append({
            'stem': stem, 'opts': four, 'ans': 'ABCD'[four.index(ans)],
            'expl': expl, 'quote': expl, 'fact': expl,
            'level': lv, 'band': 'easy' if lv == 'A' else 'mid', 'slot': None,
            'type': '汽车', 'point': stem,
        })
    if unknown:
        print('疑似撞库 %d 道（照收，仅提示）：' % len(unknown))
        for s, sc in unknown:
            print('   %.2f %s' % (sc, s))
    for i, q in enumerate(out, 1):
        print('%2d. %s' % (i, q['stem']))
        print('    答案 %s | %s' % (q['ans'], q['expl']))
    n = make_topic.save_to_bank(THEME, out, 'topic')
    print('DONE 入库 %d 道' % n)

    stems = {q['stem'] for q in out}
    bank2 = json.load(open(os.path.join(HERE, 'topic-unified.json'), encoding='utf-8'))
    fixed = 0
    for x in bank2:
        if x.get('stem') in stems and (x.get('src') or '') == '%s专题' % THEME:
            tag_bank.set_tags(x['id'], TAGS)
            fixed += 1
    print('补标签 %d 道：%s' % (fixed, '、'.join(TAGS)))


if __name__ == '__main__':
    main()
