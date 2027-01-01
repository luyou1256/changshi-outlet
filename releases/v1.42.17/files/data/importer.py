# -*- coding: utf-8 -*-
"""把外部题库导进本项目：只收符合出片标准的题，全部标记为待补解析。

来源：
  CMMLU（4 选项选择题）        data/ext/cmmlu/*.csv
  InternLM-History（历史判断） data/ext/ilm.json
"""
import os, io, json, re, csv, glob, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.join(HERE, 'ext')
sys.path.insert(0, HERE)
from pick import stem_ok, MAX_OPT, MAX_STEM

CMMLU_TOPIC = {
    'elementary_commonsense': '生活常识',
    'chinese_civil_service_exam': '人文常识',
    'chinese_driving_rule': '科目一',
    'chinese_history': '人文常识',
    'world_history': '人文常识',
    'chinese_food_culture': '生活常识',
    'global_facts': '地理国情',
    'arts': '人文常识',
    'high_school_geography': '地理国情',
    'astronomy': '科技常识',
}

# 历史判断题里这些字样说明是材料分析，不适合一屏一句话
MATERIAL = ('材料', '下图', '上图', '表格', '阅读下列', '结合所学', '据图')


def load_cmmlu():
    out, drop = [], {}
    for f in sorted(glob.glob(os.path.join(EXT, 'cmmlu', '*.csv'))):
        name = os.path.basename(f)[:-4]
        for i, r in enumerate(csv.DictReader(io.open(f, encoding='utf-8'))):
            q = (r['Question'] or '').strip()
            opts = [(r[k] or '').strip() for k in 'ABCD']
            a = (r['Answer'] or '').strip()
            if a not in 'ABCD' or len(set(opts)) < 4:
                continue
            if not (8 <= len(q) <= MAX_STEM) or not stem_ok(q):
                continue
            if max(len(o) for o in opts) > MAX_OPT:
                continue
            out.append(dict(
                id='cmmlu-%s-%d' % (name, i),
                src='CMMLU', mod='常识', topic=CMMLU_TOPIC.get(name, '人文常识'),
                stem=q, opts=[dict(k='ABCD'[j], v=v) for j, v in enumerate(opts)],
                ans=a, expl='', neg=('错误' in q or '不属于' in q),
                year='', region=''))
    return out


def load_ilm():
    path = os.path.join(EXT, 'ilm.json')
    if not os.path.exists(path):
        return []
    data = json.load(io.open(path, encoding='utf-8'))
    out, seen = [], set()
    for i, x in enumerate(data):
        conv = x.get('conversation') or []
        if not conv:
            continue
        q = (conv[0].get('input') or '').strip()
        a = (conv[0].get('output') or '').strip()
        if not a.startswith(('正确', '错误')):
            continue
        # 去掉问句尾巴和前缀引导语
        q = re.sub(r'^(以下|下列)(关于|说法|表述)?[^，。]{0,6}[，,]?\s*', '', q)
        q = re.sub(r'(这句话|这种说法|以上说法|该说法)?(是否)?(对|正确)吗?[？?]\s*$', '', q).strip()
        q = re.sub(r'\s*[，,]?\s*$', '', q)
        if len(q) < 10 or len(q) > 38:
            continue
        if any(k in q for k in MATERIAL):
            continue
        if not q.endswith(('。', '！', '？')):
            q += '。'
        q = q.replace('（ ）', '').replace('（）', '')
        if not stem_ok(q):
            continue
        key = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', q)
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(id='ilm-%d' % i, src='InternLM', mod='历史', topic='人文常识',
                        stem=q, ans='A' if a.startswith('正确') else 'B',
                        expl='', year='', region=''))
    return out


def merge_into(filename, new_items, id_prefix):
    path = os.path.join(HERE, filename)
    items = json.load(io.open(path, encoding='utf-8')) if os.path.exists(path) else []
    exists = {x['id'] for x in items}
    stems = {re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', x['stem']) for x in items}
    added = 0
    for x in new_items:
        if x['id'] in exists:
            continue
        key = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', x['stem'])
        if key in stems:
            continue
        items.append(x)
        stems.add(key)
        added += 1
    json.dump(items, io.open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return added, len(items)


def main():
    cm = load_cmmlu()
    il = load_ilm()
    print('CMMLU 合格选择题：%d' % len(cm))
    print('中学历史 合格判断题：%d' % len(il))

    a1, n1 = merge_into('unified.json', cm, 'cmmlu')
    a2, n2 = merge_into('judge-bank.json', il, 'ilm')
    print('\n写入选择题库：新增 %d，共 %d' % (a1, n1))
    print('写入判断题库：新增 %d，共 %d' % (a2, n2))
    print('\n注意：新题全部没有解析，出片前需要补（ai_fill.py 或 fix_expl.py）')


if __name__ == '__main__':
    main()
