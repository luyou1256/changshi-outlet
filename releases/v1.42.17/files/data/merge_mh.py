# -*- coding: utf-8 -*-
"""把《百万英雄》+ AI 造好的干扰项，转成和 unified.json 一样的结构。

这样选题逻辑（pick.py）不用改，直接就能从这批题里抽。
没经过 ai_options.py 补选项的题会被跳过——缺干扰项的题进不了四选一。
"""
import io
import os
import re
import json

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, 'mh-bank.json')
OUT = os.path.join(HERE, 'mh-unified.json')


# 时效题／营销题：2018 年的「我和西瓜视频独家出品的节目」放到今天毫无意义
BAD = ('今年', '去年', '目前', '现在', '最新', '截至', '本届', '现任',
       '独家', '冠名', '赞助', '代言', '热播', '上映', '阅兵', '周年', '全会')
# 应用题要动笔算，快问快答里观众来不及
CALC = ('总共需要', '实际花了', '一共要', '多少元', '需要花', '打折', '几折')
# 百万英雄里也混着驾考类题，同样有「法规变了答案就变」的问题，一起剔掉
DRIVE = ('机动车', '驾驶证', '行车', '车辆', '车道', '路口', '红绿灯', '违章',
         '安全带', '超车', '限速', '泊位', '交警', '酒驾', '醉驾', '酒精含量',
         '扣留', '吊销', '记分')
# 要动笔算的题：快问快答里观众来不及
MATH = ('计算公式', '三位数', '两位数', '四位数', '七巧板', '等于多少', '除以',
        '乘以', '一个数', '求这个', '×', '÷', '小瓜', '之和', '布灯', 'lg', 'log', '=')
# 品牌/机型/广告：一过时就废，而且像广告
BRAND = ('三星', '盖乐世', '苹果', '华为', '小米', 'iPhone', '肯德基', '麦当劳',
         '星巴克', '可口可乐', '百事', '耐克', '阿迪', '配色', '代言人',
         '冠名', '赞助', '独家')


def main():
    items = json.load(io.open(BANK, encoding='utf-8'))
    # 批量生成还在跑的时候，缓存里已经有可用的结果，先用上，别等全量跑完
    cache = {}
    cp = os.path.join(HERE, 'opts_cache.json')
    if os.path.exists(cp):
        cache = json.load(io.open(cp, encoding='utf-8'))
    out, skip = [], 0
    for x in items:
        if any(b in x['stem'] for b in BAD + CALC + DRIVE + MATH + BRAND):
            skip += 1
            continue
        # 数字堆得太多的基本都是算术题（「2个绿灯4个白灯…第173个」），历史年份只有一两个
        if len(re.findall(r'\d', x['stem'])) >= 4 and any(
                w in x['stem'] for w in ('元', '岁', '个', '米', '分', '倍', '色', '灯', '多少')):
            skip += 1
            continue
        if False:
            skip += 1
            continue
        c = cache.get(x['id'])
        if c:
            x = dict(x, opts_ai=c.get('opts'), expl_ai=c.get('expl'))
        opts = (x.get('opts_ai') or [])
        if len(opts) != 3 or len(set(opts)) != 3 or x['ans'] in opts:
            skip += 1
            continue
        allopts = list(opts) + [x['ans']]
        # 选项字母按渲染顺序给，答案位跟着算
        out.append(dict(
            id=x['id'], src='百万英雄', mod='直播答题', topic=x['topic'] or '百科',
            stem=x['stem'],
            opts=[{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(allopts)],
            ans='ABCD'[allopts.index(x['ans'])],
            expl=(x.get('expl_ai') or '').strip(),
            neg=False, year=x.get('year') or '', region='',
        ))
    json.dump(out, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('可用 %d 条，跳过 %d 条（还没有干扰项）→ %s' % (len(out), skip, OUT))
    for x in out[:5]:
        print('  %s' % x['stem'][:36])
        print('     ' + ' | '.join('%s.%s' % (o['k'], o['v']) for o in x['opts']) + ' => ' + x['ans'])


if __name__ == '__main__':
    main()
