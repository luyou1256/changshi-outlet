# -*- coding: utf-8 -*-
"""清洗 ERRRC 行测题库：只保留能直接做成竖屏选择题的题目。"""
import os, re, json, html, collections

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'xcz')
DIRS = ['02-常识判断', '01-政治理论']

IMG_TAG = re.compile(r'<img[^>]*>', re.I)
ANY_TAG = re.compile(r'</?[a-zA-Z][^>]*>')
TABLE_ROW = re.compile(r'^\s*\|.*\|\s*$', re.M)

# 题干里出现这些词，说明题目依赖图形/表格
NEED_VISUAL = ['如图', '下图', '图中', '上图', '下表', '表中', '如图所示', '图中所示',
               '下图所示', '表格', '示意图', '漫画', '这幅', '下图是']


def strip_tags(s: str) -> str:
    s = IMG_TAG.sub('', s)
    s = ANY_TAG.sub('', s)
    s = html.unescape(s)
    s = s.replace('\u00a0', ' ').replace('\u3000', ' ')
    s = re.sub(r'[ \t]+', ' ', s)
    return s.strip()


def split_answers(expl: str, ans: str):
    """从官方解析里挑出跟答案相关的第一句。"""
    txt = strip_tags(expl)
    txt = re.sub(r'\s*\n\s*', '', txt)
    if not txt:
        return ''
    # 优先抓「A项正确，……」/「A项错误，……」
    m = re.search(rf'{ans}项(?:说法)?(?:正确|错误|中)[，、：:]?\s*(.+)', txt)
    seg = m.group(1) if m else txt
    # 截到第一个句号 / 分号
    seg = re.split(r'[。；]', seg)[0].strip()
    if len(seg) < 8:
        seg = re.split(r'[。；]', txt)[0].strip()
    return seg


def parse_file(path, module):
    raw = open(path, encoding='utf-8', errors='ignore').read()
    meta = {}
    m = re.match(r'^---\n(.*?)\n---\n', raw, re.S)
    body = raw
    if m:
        for line in m.group(1).split('\n'):
            if ':' in line:
                k, v = line.split(':', 1)
                meta[k.strip().strip('"')] = v.strip().strip('"')
        body = raw[m.end():]

    stem_title = ''
    tm = re.search(r'^# (.+)$', body, re.M)
    if tm:
        stem_title = tm.group(1).strip()

    items = []
    for block in re.split(r'\n## ', body)[1:]:
        head, _, rest = block.partition('\n')
        hm = re.match(r'第\s*(\d+)\s*题\s*<sub>(.*?)</sub>', head)
        if not hm:
            continue
        no = int(hm.group(1))
        sub = hm.group(2)
        qid = ''
        topic = ''
        qm = re.search(r'qid\s*(\d+)', sub)
        if qm:
            qid = qm.group(1)
        tt = re.split(r'·', sub)
        if len(tt) > 1:
            topic = tt[-1].strip()

        parts = re.split(r'\n-\s\*\*', rest)
        stem = strip_tags(parts[0])
        opts = []
        for p in parts[1:]:
            om = re.match(r'([A-D])\*\*\.\s*(.*)', p)
            if om:
                val = om.group(2).split('\n')[0]
                opts.append([om.group(1), strip_tags(val).replace('✅', '').strip()])

        am = re.search(r'\*\*答案\*\*[：:]\s*([A-D])', rest)
        answer = am.group(1) if am else ''
        em = re.split(r'\*\*官方解析\*\*', rest)
        expl_raw = em[1] if len(em) > 1 else ''

        items.append(dict(
            qid=qid or f'{os.path.basename(path)}#{no}',
            no=no,
            topic=topic,
            stem=stem,
            options=opts,
            answer=answer,
            explanation=split_answers(expl_raw, answer),
            expl_has_img='<img' in expl_raw,
            paper=meta.get('试卷', stem_title),
            year=meta.get('年份', ''),
            region=meta.get('地区', ''),
            module=module,
        ))
    return items


def judge(it):
    """返回 (keep, reason)"""
    stem, opts = it['stem'], it['options']
    if len(opts) != 4:
        return False, '选项数不为4'
    if not it['answer'] or it['answer'] not in 'ABCD':
        return False, '无答案'
    if any(x == '' for _, x in opts):
        return False, '选项为空'
    if len(stem) < 6:
        return False, '题干过短'
    if len(stem) > 70:
        return False, '题干过长'
    if max(len(x) for _, x in opts) > 26:
        return False, '选项过长'
    if any(k in stem for k in NEED_VISUAL):
        return False, '依赖图/表'
    if TABLE_ROW.search(stem):
        return False, '题干含表格'
    if len(it['explanation']) < 8:
        return False, '解析过短/缺失'
    # 选项里出现"无法判断""以上均"这类，快问快答节奏很差
    joined = ''.join(x for _, x in opts)
    if '以上' in joined and ('均' in joined or '都' in joined):
        return False, '含「以上均」选项'
    return True, ''


def main():
    all_items, reasons = [], collections.Counter()
    for d in DIRS:
        folder = os.path.join(ROOT, d)
        if not os.path.isdir(folder):
            continue
        module = d.split('-', 1)[1]
        for fn in sorted(os.listdir(folder)):
            if not fn.endswith('.md'):
                continue
            for it in parse_file(os.path.join(folder, fn), module):
                ok, why = judge(it)
                if ok:
                    it['negative'] = ('错误' in it['stem'])
                    all_items.append(it)
                else:
                    reasons[why] += 1

    # 去重：题干去掉标点后作为指纹
    seen, uniq = set(), []
    for it in all_items:
        key = re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', it['stem'])
        if key in seen:
            reasons['与已有题重复'] += 1
            continue
        seen.add(key)
        uniq.append(it)

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'quiz-bank.json')
    json.dump(uniq, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('保留', len(uniq), '题 ->', out)
    print('剔除合计', sum(reasons.values()))
    for k, v in reasons.most_common():
        print(f'  {k}: {v}')
    print('\n按考点:')
    for k, v in collections.Counter(x['topic'] for x in uniq).most_common(12):
        print(f'  {k or "(未标注)"}: {v}')
    print('\n按年份:')
    for k, v in sorted(collections.Counter(x['year'] for x in uniq).items()):
        print(f'  {k}: {v}')
    print('\n选非题占比: %.0f%%' % (100 * sum(1 for x in uniq if x['negative']) / len(uniq)))
    print('题干平均字数: %.0f' % (sum(len(x['stem']) for x in uniq) / len(uniq)))


if __name__ == '__main__':
    main()
