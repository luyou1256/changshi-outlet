# -*- coding: utf-8 -*-
"""解析补写工作流：导出待补题 -> 人工/AI 填 -> 回灌题库。

用法：
  python fix_expl.py dump 60            # 导出 60 条到 fix-batch.json
  python fix_expl.py apply fix-batch.json   # 把填好的写回 expl_ai
  python fix_expl.py stat               # 看还剩多少
"""
import os, io, json, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ['unified.json', 'judge-bank.json']
JUNK = ('本题考查', '本题主要', '本题旨在', '故本题', '综上')


def load_all():
    out = []
    for fn in FILES:
        for x in json.load(io.open(os.path.join(HERE, fn), encoding='utf-8')):
            x['_fn'] = fn
            out.append(x)
    return out


def need_fix(x):
    if (x.get('expl_ai') or '').strip():
        return False
    e = (x.get('expl') or '').strip()
    return len(e) < 12 or any(w in e[:10] for w in JUNK)


def salvageable(x):
    """题目本身能上片的，才值得补解析。"""
    from pick import stem_ok, MAX_OPT, MAX_STEM
    st = x['stem']
    if not (8 <= len(st) <= MAX_STEM):
        return False
    if not stem_ok(st):
        return False
    opts = x.get('opts') or x.get('options') or []
    if opts and isinstance(opts[0], dict):
        opts = [o['v'] for o in opts]
    if len(opts) == 4 and max(len(o) for o in opts) > MAX_OPT:
        return False
    return True


def cmd_dump(n):
    items = [x for x in load_all() if need_fix(x) and salvageable(x)]
    print('还待补 %d 条，本次导出前 %d 条' % (len(items), min(n, len(items))))
    out = []
    for x in items[:n]:
        opts = x.get('opts') or x.get('options') or []
        if opts and isinstance(opts[0], dict):
            opts = [o['v'] for o in opts]
        out.append(dict(id=x['id'], stem=x['stem'], opts=opts, ans=x['ans'],
                        old=(x.get('expl') or '')[:40], topic=x.get('topic', ''),
                        expl_ai=''))
    path = os.path.join(HERE, 'fix-batch.json')
    json.dump(out, io.open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已导出 ->', path)
    for i, x in enumerate(out, 1):
        print('%2d. [%s] %s' % (i, x['ans'], x['stem'][:56]))
        print('     %s' % ' / '.join('%s.%s' % ('ABCD'[j], v) for j, v in enumerate(x['opts'])))
    return out


def cmd_apply(path):
    fix = json.load(io.open(path, encoding='utf-8'))
    table = {x['id']: (x.get('expl_ai') or '').strip() for x in fix}
    table = {k: v for k, v in table.items() if v}
    if not table:
        print('文件里没有填好的 expl_ai')
        return
    hit = 0
    for fn in FILES:
        p = os.path.join(HERE, fn)
        items = json.load(io.open(p, encoding='utf-8'))
        changed = False
        for x in items:
            if x['id'] in table:
                x['expl_ai'] = table[x['id']]
                hit += 1
                changed = True
        if changed:
            json.dump(items, io.open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('写回 %d 条（文件里 %d 条）' % (hit, len(table)))


def cmd_stat():
    items = load_all()
    left = sum(1 for x in items if need_fix(x) and salvageable(x))
    done = sum(1 for x in items if (x.get('expl_ai') or '').strip())
    print('题库 %d 条；已补写 %d 条；还差 %d 条' % (len(items), done, left))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'stat'
    if cmd == 'dump':
        cmd_dump(int(sys.argv[2]) if len(sys.argv) > 2 else 50)
    elif cmd == 'apply':
        cmd_apply(sys.argv[2])
    else:
        cmd_stat()
