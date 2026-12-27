# -*- coding: utf-8 -*-
"""导入 cn-math-taxonomy 的中小学题库（16,419 题，覆盖 10 个学科）。

按麻坡的口径筛：
- 只要小学到初中（grade ≤ 9），高中及以上全剔
- 不要英语；语文只要古诗文（诗歌），不要阅读理解/作文
- 数学只要「概念/定理」，计算题和应用题走 pick.is_math_calc 再筛一遍
- 重点历史、地理、物理；化学、生物、小学科学顺带收
- 不要道德与法治（条文和时政口径容易变，跟驾考一个毛病）
- 带图的题（figure）全剔，卡片上没有图
"""
import io
import os
import re
import sys
import json
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
K12 = os.path.join(HERE, 'ext', 'k12')
OUT = os.path.join(HERE, 'k12-bank.json')

# domain -> 我们这边的学科名
DOMAIN_SUBJECT = {
    # 历史
    '中国古代史': '历史', '中国近代史': '历史', '中国现代史': '历史',
    '世界古代史': '历史', '世界近代史': '历史', '世界现代史': '历史',
    # 地理
    '中国地理': '地理', '世界地理': '地理', '地球与地图': '地理',
    # 物理
    '运动和相互作用': '物理', '能量': '物理',
    # 化学
    '物质的性质与应用': '化学', '物质': '化学', '物质的化学变化': '化学',
    '物质的组成与结构': '化学', '科学探究与化学实验': '化学',
    # 生物
    '生物的多样性': '生物', '生物体的结构层次': '生物', '遗传与进化': '生物',
    '植物的生活': '生物', '人体生理与健康': '生物', '生物与环境': '生物',
    # 小学科学（物化地的启蒙）
    '物质科学': '科学', '生命科学': '科学', '地球与宇宙科学': '科学',
    '技术与工程': '科学', '自然与环境': '科学',
    # 语文：只要诗歌
    '古诗文积累': '诗词',
    # 数学：只要几何里的概念
    '图形与几何': '数学',
}

BAD_STEM = ('下图', '上图', '如图', '图中', '表格', '图片', '下表', '示意图',
            '根据右图', '观察图', '这幅')


def norm(s):
    s = (s or '').replace('\u3000', ' ').replace('\xa0', ' ')
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def main():
    qs = json.load(io.open(os.path.join(K12, 'q.json'), encoding='utf-8'))
    tp = {t['id']: t for t in json.load(io.open(os.path.join(K12, 't.json'), encoding='utf-8'))}

    sys.path.insert(0, HERE)
    import pick

    stat = collections.Counter()
    rows = []
    for q in qs:
        stat['总题'] += 1
        t = tp.get(q.get('topicId'))
        if not t:
            stat['无知识点'] += 1
            continue
        if t['grade'] > 9:
            stat['高中及以上'] += 1
            continue
        if t['grade'] < 3:
            stat['一二年级太浅'] += 1
            continue
        subj = DOMAIN_SUBJECT.get(t['domain'])
        if not subj:
            stat['学科不收'] += 1
            continue
        if q['type'] != 'choice':
            stat['非选择'] += 1
            continue
        if q.get('figure'):
            stat['带图'] += 1
            continue
        ch = q.get('choices') or []
        if len(ch) != 4:
            stat['选项数≠4'] += 1
            continue
        stem = norm(q['prompt'])
        if not (6 <= len(stem) <= 46):
            stat['题干长度'] += 1
            continue
        if any(b in stem for b in BAD_STEM):
            stat['题干指向图'] += 1
            continue
        if not pick.stem_ok(stem, allow_politic=False):
            stat['题干不合格'] += 1
            continue
        if pick.is_math_calc(stem):
            stat['计算题'] += 1
            continue
        texts = [norm(c['text']) for c in ch]
        if any(not x for x in texts) or len(set(texts)) != 4:
            stat['选项为空或重复'] += 1
            continue
        if max(len(x) for x in texts) > 12:
            stat['选项过长'] += 1
            continue
        ans_key = str(q['answer']).strip().upper()
        keys = [str(c['key']).strip().upper() for c in ch]
        if ans_key not in keys:
            stat['答案对不上'] += 1
            continue
        ans_text = texts[keys.index(ans_key)]
        expl = norm(q.get('explanation') or '')
        rows.append(dict(
            id='k12-' + q['id'], src='K12', mod='中小学', topic=subj,
            stem=stem, opts=texts, ans='ABCD'[texts.index(ans_text)],
            expl=expl, grade=t['grade'], domain=t['domain'],
        ))
        stat['保留'] += 1

    # 同一道题可能在多个知识点下重复出现
    seen, uniq = set(), []
    for r in rows:
        k = r['stem'] + '|' + '|'.join(sorted(r['opts']))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)

    json.dump(uniq, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    rows = [dict(id=x['id'], src='K12', mod='中小学', topic=x['topic'], stem=x['stem'],
                 opts=[{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(x['opts'])],
                 ans=x['ans'], expl=x['expl'], neg=False, year='', region='',
                 diff=0 if x['grade'] <= 5 else (1 if x['grade'] <= 7 else 2))
            for x in uniq]
    json.dump(rows, io.open(os.path.join(HERE, 'k12-unified.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print('原始 %d 道' % stat['总题'])
    for k, v in stat.most_common():
        if k in ('总题', '保留'):
            continue
        print('  剔除 %-10s %d' % (k, v))
    print('\n保留 %d 道，去重后 %d 道' % (stat['保留'], len(uniq)))
    print('学科分布', dict(collections.Counter(x['topic'] for x in uniq).most_common()))
    print('年级分布', dict(sorted(collections.Counter(x['grade'] for x in uniq).items())))
    print()
    for x in uniq[:10]:
        print('  [%s·%d年级] %s' % (x['topic'], x['grade'], x['stem'][:40]))
        print('     ', ' / '.join(x['opts']), '=>', x['ans'])


if __name__ == '__main__':
    main()
