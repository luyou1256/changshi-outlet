# -*- coding: utf-8 -*-
"""从 unified.json 取题，套进竖屏模板，生成可直接截图的 HTML。"""
import os, json, re, io, random, math

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TPL = os.path.join(ROOT, 'quiz-card-v2.html')
OUT = os.path.join(ROOT, 'quiz-cards-v3.html')

# 想让哪几道题上片，就写在这里；按关键字从 unified.json 里找
PICK = [
    {'src': '驾考', 'kw': '涉水路段', 'no': '02'},
    {'src': '驾考', 'kw': '路边停车', 'no': '05'},
    {'src': '行测', 'kw': '螳螂捕蝉', 'no': '11'},
    {'src': '行测', 'kw': '四大海域', 'no': '16'},
]

HOT_WORDS = ['错误', '不正确', '不属于', '无关', '正确', '最大', '最小', '最先', '最后', '不是']
PUNCT = '，。？：；、）】」'
PER_LINE = 13  # 802px 内容宽 / 60px 字号 ≈ 13 字


def strip_tags(s):
    return re.sub(r'<[^>]+>', '', s)


def smart_break(s):
    """两行的题干，尽量断在标点后；但前后两半都不能超过一行宽。"""
    n = len(strip_tags(s))
    if n <= PER_LINE * 1.08:
        return s
    cands = []
    for i, ch in enumerate(s):
        if ch in PUNCT:
            pos = len(strip_tags(s[:i])) + 1
            tail = n - pos
            if 4 <= pos <= PER_LINE and 4 <= tail <= PER_LINE:
                cands.append((abs(pos - n / 2), i))
    if cands:
        cands.sort()
        i = cands[0][1]
        return s[:i + 1] + '<br>' + s[i + 1:]
    return s


def emphasize(s):
    for w in HOT_WORDS:
        if w in s:
            return s.replace(w, '<em>%s</em>' % w, 1)
    return s


def pick(items):
    got = []
    for p in PICK:
        hit = None
        for it in items:
            if it['src'] == p['src'] and p['kw'] in it['stem']:
                hit = it
                break
        if not hit:
            raise SystemExit('找不到题：%s / %s' % (p['src'], p['kw']))
        got.append((hit, p['no']))
    return got


def main():
    items = json.load(open(os.path.join(HERE, 'unified.json'), encoding='utf-8'))
    chosen = pick(items)

    rng = random.Random(20261122)
    rows = []
    for it, no in chosen:
        # 洗牌选项，同步重算答案位，避免一屏全是 C
        order = [0, 1, 2, 3]
        rng.shuffle(order)
        opts_v = [it['opts'][i]['v'] for i in order]
        ans = 'ABCD'[order.index('ABCD'.index(it['ans']))]

        stem = emphasize(smart_break(it['stem'])).replace("'", "\\'")
        rows.append(
            "  {\n"
            "    no:'%s', total:'20', topic:'%s',\n"
            "    stem:'%s',\n"
            "    opts:%s,\n"
            "    ans:'%s',\n"
            "    expl:%s\n"
            "  }" % (
                no, it['topic'], stem,
                json.dumps(opts_v, ensure_ascii=False), ans,
                json.dumps(it['expl'], ensure_ascii=False).replace('"', "'")
            )
        )
    qs = 'const QS = [\n' + ',\n'.join(rows) + '\n];'

    html = io.open(TPL, encoding='utf-8').read()
    new, n = re.subn(r'const QS = \[.*?\n\];', qs, html, flags=re.S)
    if n != 1:
        raise SystemExit('模板里没找到 QS 数组，替换数=%d' % n)
    io.open(OUT, 'w', encoding='utf-8').write(new)

    print('生成', OUT)
    for it, no in chosen:
        print(f"  {no} [{it['topic']}] {it['stem'][:34]}  答案 {it['ans']}")


if __name__ == '__main__':
    main()
