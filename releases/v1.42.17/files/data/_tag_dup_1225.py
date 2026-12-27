# -*- coding: utf-8 -*-
"""撞库题的存量题补新标签（2026-12-25）。

麻坡定的规则：新增一批题时，撞库被剔除的那部分不再只是丢掉——
把这一批的新标签补到库里对应的那道老题上（合并，不覆盖原有标签），
这样「限定标签」抽题时也能抽到它们。

本批：日军罪行 30 题里剔的 7 道，其中 5 道是库里已有同题/同事实 → 补标签：
  2  731部队的正式番号    → rs-027         「731部队的正式名称是？」
  6  河北丰润惨案          → tp-12030412-04 「抗战时期日军在河北丰润制造了哪起惨案？」
  10 三光政策内容          → tp-12030412-10 「抗战时期日军在华北推行三光政策，其内容是什么？」
  22 抗战总伤亡 3500 万    → jg-3517       「抗日战争中中国军民伤亡总人数约为？」
  30 “荣”字 1644 部队      → hz-0338       「以下哪支是731部队设在南京的分支细菌战部队？」
另 2 道不补：
  24 赴日劳工 38935 人 —— 与新题 tp-12250101-13「赴日约4万人」同一事实，已是本标签的新题；
  26 重庆大轰炸 4700 余架次 —— 数字与官方口径冲突，本来就该弃。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tag_bank

NEW_TAG = {'日军罪行': '战争'}
DUP_TO_EXISTING = {
    'rs-027': '2 731部队正式番号',
    'tp-12030412-04': '6 河北丰润惨案',
    'tp-12030412-10': '10 三光政策内容',
    'jg-3517': '22 抗战总伤亡3500万',
    'hz-0338': '30 “荣”字1644部队',
}

changed = 0
for qid, why in DUP_TO_EXISTING.items():
    before = tag_bank.load_tags().get(qid)
    ok = tag_bank.add_tags(qid, NEW_TAG)
    after = tag_bank.load_tags().get(qid)
    changed += 1 if ok else 0
    print('%s %s | %-16s | %s -> %s' % ('+' if ok else '=', qid, why, before, after))
print('changed', changed)
