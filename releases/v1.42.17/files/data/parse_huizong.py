# -*- coding: utf-8 -*-
"""解析「全部题目_汇总.txt」：105 个音频文件、1748 道题的结构化文本。

跟家国那批不一样——这批题干/答案/解析本来就是分开的，不用模型拆，
正则就能拿。答案前面带 A./B. 选项字母，那只是录音时的选项位，没有别的选项文本，
丢掉字母只留答案文字。

体检重点：
- 口算题（小学数学四则混合运算）整批不能要，观众来不及算
- 错别字辨析题整批不能要：干扰项跟正确答案读音一样，配音念出来分不出对错
- 图上才成立的题、答案为空、答案太长的，单独标出来
"""
import io
import os
import re
import json
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = r'C:\Users\Mike\Documents\xwechat_files\Ford_Xu_16ab\msg\file\2026-11\全部题目_汇总.txt'
OUT = os.path.join(HERE, 'huizong-raw.json')

# 整期不要的主题
DROP_THEME = ('口算', '四则混合运算', '错别字')

FIG_WORDS = ('下图', '上图', '如图', '图中', '图片', '下表', '这图', '图标')


def parse():
    txt = io.open(SRC, encoding='utf-8').read()
    blocks = txt.split('音频文件：')
    rows = []
    for bi, b in enumerate(blocks[1:], 1):
        head = b.split('\n', 1)[0].strip()
        m = re.search(r'主题：(.+)', b)
        theme = m.group(1).strip() if m else ''
        body = b.split('\n\n', 1)[1] if '\n\n' in b else b
        # 按「1. 」切题，题号可能跳号
        parts = re.split(r'\n\s*(\d{1,3})\.\s*', '\n' + body)
        # parts: ['', '1', '题干...', '2', '题干...', ...]
        for i in range(1, len(parts) - 1, 2):
            no, seg = parts[i], parts[i + 1]
            seg = seg.strip()
            mq = re.split(r'\n\s*答案[:：]', seg, 1)
            stem = re.sub(r'\s+', '', mq[0]).strip()
            ans_raw = ''
            expl = ''
            if len(mq) > 1:
                rest = mq[1]
                ma = re.split(r'\n\s*解析[:：]', rest, 1)
                ans_raw = ma[0].strip()
                if len(ma) > 1:
                    expl = re.sub(r'\s+', '', ma[1]).strip()
            letter = ''
            m2 = re.match(r'^([A-Da-d])\s*[.、．]\s*(.*)$', ans_raw, re.S)
            if m2:
                letter, ans = m2.group(1).upper(), m2.group(2)
            else:
                ans = ans_raw
            ans = re.sub(r'\s+', ' ', ans).strip()
            rows.append(dict(file=bi, audio=head, theme=theme, no=int(no),
                             stem=stem, letter=letter, ans=ans, expl=expl))
    return rows


def main():
    rows = parse()
    print('解析出 %d 道题，来自 %d 个音频块' % (len(rows), len(set(r['file'] for r in rows))))

    stat = collections.Counter()
    keep = []
    for r in rows:
        stat['总'] += 1
        if any(k in r['theme'] for k in DROP_THEME):
            stat['整期不要（口算/错别字）'] += 1
            continue
        if not r['ans']:
            stat['答案为空'] += 1
            continue
        if len(r['stem']) < 6:
            stat['题干太短'] += 1
            continue
        if any(w in r['stem'] for w in FIG_WORDS):
            stat['指向图片'] += 1
            continue
        keep.append(r)

    json.dump(rows, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n有答案 %d（空答案 %d）' % (
        sum(1 for r in rows if r['ans']), sum(1 for r in rows if not r['ans'])))
    for k, v in stat.most_common():
        if k == '总':
            continue
        print('  剔除 %-18s %d' % (k, v))
    print('\n剩下 %d 道' % len(keep))
    L = collections.Counter(len(r['ans']) for r in keep)
    print('答案长度分布', dict(sorted(L.items())))
    print('题干长度 >40 的', sum(1 for r in keep if len(r['stem']) > 40))
    print('无解析的', sum(1 for r in keep if not r['expl']))
    print('\n按主题：')
    for t, c in collections.Counter(r['theme'] for r in keep).most_common():
        print('  %-32s %d' % (t, c))


if __name__ == '__main__':
    main()
