# -*- coding: utf-8 -*-
"""让另一个模型审题：题干是否完整、选项是否合理、答案对不对、解析能不能念。

输出结构化结果，供网页逐条采纳或剔除。
"""
import os, io, json, re
from concurrent.futures import ThreadPoolExecutor, as_completed
import ai_client

SYS = '''你是公考/驾考题库的审校员。给你一道单选题，逐项检查后只输出 JSON，不要任何多余文字。

检查项：
1. stem_ok：题干是否完整。缺字（如「以为依据」缺了括号里的字）、有填空位、句子不通，都算不合格。
2. answer_ok：标注的答案是否真的正确。只有你能明确指出错在哪里（正确项是什么、
   依据是什么，比如出自哪本书哪一回）时才判 false；拿不准就把 ans_confidence
   填 0.5 以下、answer_ok 保持 true。判 false 时 reason 必须写清正确项和依据。
   不要因为「常见题库的答案不一样」就判错——那种情况往往是题库本身写错了。
3. ans_new：答案错了的时候，填**正确选项的字母**（A/B/C/D 之一）；答案没错就填空字符串。
   只填一个字母，不要写选项内容——程序要拿它直接改答案。
   如果正确的内容不在任何选项里，ans_new 也留空（这种题该剔除，不是改答案）。
3. expl_ok：原解析是否有用。以「本题考查…」开头的、只是复述题干、或者与答案无关的，都算没用。
4. expl_new：把解析重写成一句 18-30 字的大白话，直接讲为什么是这个答案。日常口语，不要「本题考查」「根据规定」。宁可信息少一点，也不要编造原文没有的事实。

输出格式（严格 JSON）：
{"stem_ok":true,"stem_issue":"","answer_ok":true,"ans_new":"","ans_confidence":0.9,
 "expl_ok":false,"expl_new":"这句就是重写后的解析。","verdict":"keep","reason":""}

verdict 取值：keep（能用）/ fix（改解析后能用）/ drop（题本身坏了，建议剔除）

只输出那个 JSON 对象，任何解释、分析、自我辩论都算错。'''


def build_prompt(it):
    opts = it.get('opts') or []
    lines = ['题干：' + it['stem'],
             '选项：' + ' / '.join('%s. %s' % ('ABCD'[i], v) for i, v in enumerate(opts)),
             '标注答案：' + it['ans'],
             '现有解析：' + (it.get('expl') or '（空）')]
    return '\n'.join(lines)


def parse_json(s):
    s = s.strip()
    s = re.sub(r'^```(?:json)?|```$', '', s, flags=re.M).strip()
    m = re.search(r'\{[\s\S]*\}', s)
    if not m:
        raise ValueError('没有 JSON')
    return json.loads(m.group(0))


def check_one(it, conf=None):
    # 审题是这套流程里唯一需要「真判断」的活，走强模型（没配就回落普通）
    raw = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': build_prompt(it)}],
                         conf=conf, temperature=0.1, max_tokens=700,
                         hard=True, tag='audit', thinking=False)
    d = parse_json(raw)
    out = dict(it)
    out['ai'] = {
        'stem_ok': bool(d.get('stem_ok', True)),
        'ans_new': '',
        'stem_issue': str(d.get('stem_issue') or '')[:80],
        'answer_ok': bool(d.get('answer_ok', True)),
        'ans_confidence': float(d.get('ans_confidence') or 0.8),
        'expl_ok': bool(d.get('expl_ok', True)),
        'verdict': d.get('verdict') if d.get('verdict') in ('keep', 'fix', 'drop') else 'keep',
        'reason': str(d.get('reason') or '')[:100],
        'expl_new': str(d.get('expl_new') or '').strip()[:120],
        'error': '',
    }
    # 改答案的字段单独校验：必须是个合法选项、和原答案不同、这个选项真的存在。
    # 模型有时会顺手写「B.司马光」或者中文「乙」，一律当没给。
    an = str(d.get('ans_new') or '').strip().upper()
    if an.endswith('.'):
        an = an[:-1]
    if an in ('A', 'B', 'C', 'D') and not out['ai']['answer_ok'] \
            and an != str(it.get('ans') or '').upper() \
            and 'ABCD'.index(an) < len(it.get('opts') or []):
        out['ai']['ans_new'] = an

    # 模型说解析不行但没给新的，就别乱改
    if out['ai']['verdict'] == 'fix' and len(out['ai']['expl_new']) < 8:
        # 只是答案错了、解析没得改的情况要留着，verdict 仍算 fix
        if out['ai']['ans_new']:
            out['ai']['expl_new'] = out['ai']['expl_new'] or ''
        else:
            out['ai']['verdict'] = 'keep'
    return out


def check_items(items, conf=None, workers=4):
    results = [None] * len(items)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(check_one, it, conf): i for i, it in enumerate(items)}
        for f in as_completed(futs):
            i = futs[f]
            try:
                results[i] = f.result()
            except Exception as e:
                r = dict(items[i])
                r['ai'] = {'error': str(e)[:120], 'verdict': 'keep'}
                results[i] = r
    return [r for r in results if r]


def main():
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else 'episode.json'
    items = json.load(io.open(os.path.join(os.path.dirname(__file__), path), encoding='utf-8'))
    if not ai_client.ready():
        print('没配置 API Key，先运行 server 到网页里填，或者设环境变量 OPENAI_API_KEY')
        return
    res = check_items(items)
    for it in res:
        a = it['ai']
        print('[%s] %s' % (a['verdict'], it['stem'][:30]))
        if a.get('expl_new'):
            print('   新解析：', a['expl_new'])
        if a.get('reason'):
            print('   说明：', a['reason'])


if __name__ == '__main__':
    main()
