# -*- coding: utf-8 -*-
"""入库核对记录：南京大屠杀 14 题（2027-01-02，用户给题干+答案+干扰项），标签：南京大屠杀。

结论：14 题的事实库里全都有了（2026-12-27「南京大屠杀 30 题」那批 + 旧批次 tp-12042xxx / hz-* / jg-*），
按「同考点不新增」口径 0 道新增。只做两件事：

1) 修 1 道被抽题门槛挡死的存量题（用户 #13）
   tp-12272350-08 原题干「截至2025年12月，在册在世的南京大屠杀幸存者还剩多少人？」
   被 is_math_calc 误判成算术题（题干带数字 + 「还剩」「多少人」），pool_filter 永远抽不到；
   原解析压到 34 字只剩「据新华社2025年12月报道，截至2025年12月。」半截话。
   题干改为「截至2025年12月，在册在世的南京大屠杀幸存者人数约为？」（29 字，不再命中「还剩」/「多少人」）
   解析改为「新华社2025年12月报道，登记在册在世幸存者仅剩24人。」（29 字整句）。

2) 给 14 道相关存量题补「南京大屠杀」标签（只加不删）
   原带标签 90 道 → 104 道；过抽题过滤 99 道。

14 题 → 存量同考点题：
  #1 遇难人数 30万以上 → tp-12030344-02 / tp-12042020-01 / hz-0008
  #2 开始于 1937-12-13   → jg-5101（选项 11 字超限，抽不到）/ tp-12042020-03 / hz-0004
  #3 公祭日 12-13        → hz-0229 / jg-3519
  #4 持续约六周          → tp-12030427-02 / tp-12042020-02 / hz-0002
  #5 安全区主席 拉贝     → hz-0005 / tp-12042020-07
  #6 马吉拍影像          → tp-12042001-02 / tp-12042002-10
  #7 影像 105 分钟       → tp-12272350-09
  #8 安全区 25 万人      → hz-0261
  #9 草鞋峡（幕府山）    → tp-12042001-10
  #10 草鞋峡 5.7 万余人  → tp-12272350-06
  #11 松井石根 绞刑      → tp-12042001-16
  #12 李秀英 身中数刀    → tp-12042002-07
  #13 在世幸存者 24 人   → tp-12272350-08（本次修好，已可抽）
  #14 公祭日 2014 年设立 → hz-0242 / tp-01012257-08

注意：#13 的「24 人」是 2025 年 12 月的时点数，题干写明「截至2025年12月」，不会随时间变错。
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import dedup
import pick
import tag_bank

TAGS = {'南京大屠杀': '战争'}

# 已应用到 topic-unified.json（2027-01-02）；保留作记录，脚本幂等
FIX = {
    'tp-12272350-08': {
        'stem': '截至2025年12月，在册在世的南京大屠杀幸存者人数约为？',
        'expl': '新华社2025年12月报道，登记在册在世幸存者仅剩24人。',
    },
}

ADD_TAG = ['hz-0005', 'hz-0007', 'hz-0009', 'hz-0010', 'hz-0011', 'hz-0244', 'hz-0252',
           'hz-0258', 'hz-0262', 'hz-0265', 'rs-026', 'tp-12030344-02',
           'tp-12030427-02', 'tp-01012257-08']


def main():
    bank_file = os.path.join(HERE, 'topic-unified.json')
    bank = json.load(io.open(bank_file, encoding='utf-8'))
    for x in bank:
        f = FIX.get(x.get('id'))
        if not f:
            continue
        old = x['stem']
        x['stem'] = f['stem']
        x['expl'] = f['expl']
        for k in ('quote', 'fact'):
            if x.get(k) == old:
                x[k] = f['stem']
        if x.get('point') == old:
            x['point'] = f['stem']
        if isinstance(x.get('evidence'), dict):
            x['evidence']['quote'] = f['expl']
    json.dump(bank, io.open(bank_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    for q in ADD_TAG:
        tag_bank.add_tags(q, TAGS)

    tags = tag_bank.load_tags()
    ids = [q for q, t in tags.items() if isinstance(t, dict) and '南京大屠杀' in t]
    by_id = {x['id']: x for x in dedup.load_bank()}
    pool = pick.pool_filter([by_id[i] for i in ids if i in by_id], set(), True)
    print('tag 南京大屠杀 题数 %d，过抽题过滤 %d 道' % (len(ids), len(pool)))


if __name__ == '__main__':
    main()
