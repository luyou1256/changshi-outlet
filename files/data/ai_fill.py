# -*- coding: utf-8 -*-
"""批量补全题库解析：给缺解析/假解析的题逐条生成一句人话，写回 expl_ai。

作为独立进程跑，进度写到 ai-fill-status.json，网页轮询。
"""
import os, io, json, time, re
from concurrent.futures import ThreadPoolExecutor, as_completed
import ai_client
from fix_expl import load_all, need_fix, salvageable

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = os.path.join(HERE, 'ai-fill-status.json')
FILES = ['unified.json', 'judge-bank.json']
WORKERS = int(os.environ.get('AI_WORKERS', '4'))

SYS = ('你是公考/驾考常识题库的编辑。把这道题的解析写成一句 18-30 字的大白话，'
       '讲清为什么选这个答案。要求：不复述题干；不用「本题考查」「根据规定」这类套话；'
       '一句话讲完；不得编造原文没有的事实；只输出这句话。')


def save(**kw):
    st = {}
    if os.path.exists(STATUS):
        try:
            st = json.load(io.open(STATUS, encoding='utf-8'))
        except Exception:
            st = {}
    st.update(kw)
    json.dump(st, io.open(STATUS, 'w', encoding='utf-8'), ensure_ascii=False)


def prompt(it):
    opts = it.get('opts') or it.get('options') or []
    if opts and isinstance(opts[0], dict):
        opts = [o['v'] for o in opts]
    lines = ['题干：' + re.sub(r'<[^>]+>', '', it['stem'])]
    if opts:
        lines.append('选项：' + ' / '.join('%s. %s' % ('ABCD'[i], v) for i, v in enumerate(opts)))
    lines.append('正确答案：' + it['ans'])
    old = re.sub(r'<[^>]+>', '', it.get('expl') or '')
    if old and '本题考查' not in old[:8]:
        lines.append('现有解析（可参考，但不要照抄）：' + old[:200])
    return '\n'.join(lines)


def clean(s):
    s = s.strip().strip('"“”\'').strip()
    s = re.sub(r'^(改写|解析|答案)[:：]\s*', '', s)
    s = s.split('\n')[0].strip()
    if s and not s.endswith(('。', '！', '？')):
        s += '。'
    return s


def ok(s):
    return 12 <= len(s) <= 46 and not any(b in s for b in ('本题考查', '本题主要', '综上'))


def main():
    items = [x for x in load_all() if need_fix(x) and salvageable(x)]
    if not items:
        save(status='done', total=0, done=0, fail=0, msg='没有需要补的题')
        return
    save(status='running', total=len(items), done=0, fail=0, started=time.time(), msg='')
    conf = ai_client.load()
    if not (conf.get('api_key') or '').strip():
        save(status='error', msg='没有 API Key')
        return

    result = {}
    fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(ai_client.chat, [{'role': 'system', 'content': SYS},
                                           {'role': 'user', 'content': prompt(it)}],
                          conf, 0.3, 120, 45): it for it in items}
        for f in as_completed(futs):
            it = futs[f]
            try:
                s = clean(f.result())
                if ok(s):
                    result[it['id']] = s
                else:
                    fail += 1
            except Exception:
                fail += 1
            save(done=len(result), fail=fail,
                 msg='已补 %d 条，失败 %d 条，用时 %.0fs' % (len(result), fail, time.time() - t0))

    # 写回题库
    for fn in FILES:
        p = os.path.join(HERE, fn)
        data = json.load(io.open(p, encoding='utf-8'))
        changed = False
        for x in data:
            if x['id'] in result:
                x['expl_ai'] = result[x['id']]
                changed = True
        if changed:
            json.dump(data, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    save(status='done', done=len(result), fail=fail,
         msg='补完 %d 条，失败 %d 条，用时 %.0fs' % (len(result), fail, time.time() - t0))


if __name__ == '__main__':
    main()
