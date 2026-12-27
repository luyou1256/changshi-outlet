# -*- coding: utf-8 -*-
"""把行测题库和驾考题库合并成统一结构，输出可直接渲染的 unified.json。"""
import os, json, re, html, collections

HERE = os.path.dirname(os.path.abspath(__file__))


def clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


def first_sentence(s, limit=60):
    s = clean(s)
    if not s:
        return ''
    parts = re.split(r'(?<=[。！？])', s)
    out = ''
    for p in parts:
        if len(out) + len(p) > limit and out:
            break
        out += p
    return out.strip('。') or s[:limit]


def load_xingce():
    path = os.path.join(HERE, 'quiz-bank.json')
    data = json.load(open(path, encoding='utf-8'))
    out = []
    for x in data:
        out.append(dict(
            id='xc-' + str(x['qid']),
            src='行测',
            mod=x['module'],
            topic=x['topic'] or x['module'],
            stem=x['stem'],
            opts=[dict(k=k, v=v) for k, v in x['options']],
            ans=x['answer'],
            expl=x['explanation'],
            neg=bool(x['negative']),
            year=x['year'],
            region=x['region'],
        ))
    return out


IMG_HINT = ('如图', '图中', '下图', '上图', '标志', '标线', '手势', '这张图', '图片')


def load_jiakao():
    path = os.path.join(HERE, 'jk', 'q.json')
    raw = json.load(open(path, encoding='utf-8'))
    out, drop = [], collections.Counter()
    for x in raw:
        t = str(x.get('type'))
        desc = x.get('itemsDescArray') or []
        q = clean(x.get('question'))
        if t == '2':
            drop['多选题'] += 1
            continue
        if t == '3':
            drop['判断题（另走模板）'] += 1
            continue
        if len(desc) != 4:
            drop['选项数不为4'] += 1
            continue
        if x.get('coverUrl') or x.get('url'):
            drop['配图题'] += 1
            continue
        if any(k in q for k in IMG_HINT):
            drop['题干依赖图'] += 1
            continue
        if len(q) > 46:
            drop['题干过长'] += 1
            continue
        if max(len(clean(d)) for d in desc) > 20:
            drop['选项过长'] += 1
            continue
        expl = clean(x.get('answerSkillExplain')) or clean(x.get('remark'))
        expl = first_sentence(expl, 48)
        if len(expl) < 6:
            drop['解析缺失'] += 1
            continue
        out.append(dict(
            id='jk-' + x['id'],
            src='驾考',
            mod='科目一',
            topic='科目一',
            stem=q,
            opts=[dict(k='ABCD'[i], v=clean(d)) for i, d in enumerate(desc)],
            ans=x['answer'],
            expl=expl,
            neg=('错误' in q or '不正确' in q or '不属于' in q),
            year='',
            region='',
        ))
    return out, drop


def dedupe(items):
    seen, out, dup = set(), [], 0
    for it in items:
        key = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', it['stem'])
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        out.append(it)
    return out, dup


def main():
    xc = load_xingce()
    jk, jk_drop = load_jiakao()
    merged, dup = dedupe(xc + jk)
    json.dump(merged, open(os.path.join(HERE, 'unified.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    print(f'行测 {len(xc)} + 驾考可用 {len(jk)} = {len(xc) + len(jk)}，去重 {dup}，最终 {len(merged)}')
    print('\n驾考剔除原因:')
    for k, v in jk_drop.most_common():
        print(f'  {k}: {v}')
    print('\n按来源:')
    for k, v in collections.Counter(x['src'] for x in merged).most_common():
        print(f'  {k}: {v}')
    print('\n按标签:')
    for k, v in collections.Counter(x['topic'] for x in merged).most_common(12):
        print(f'  {k}: {v}')
    print('\n按题干档位:')
    tier = collections.Counter()
    for x in merged:
        n = len(x['stem'])
        tier['A ≤22字(2行)' if n <= 22 else 'B 23-33字(3行)' if n <= 33 else
             'C 34-44字(4行)' if n <= 44 else 'D 45+字(5行)'] += 1
    for k in sorted(tier):
        print(f'  {k}: {tier[k]}')
    print('\n选非题: %d (%.0f%%)' % (sum(1 for x in merged if x['neg']),
                                  100 * sum(1 for x in merged if x['neg']) / len(merged)))


if __name__ == '__main__':
    main()
