# -*- coding: utf-8 -*-
"""版本记录。

每次改代码或动题库，都往 changelog.jsonl 里追加一条，页面底部能直接看到。
版本号按 主.次.修 走：

    修（patch） 题库增减、文案措辞、小修补
    次（minor） 新功能（专题、打标、新接口）
    主（major） 结构大改（换选题逻辑、换输出规格）

用法：
    python version.py                     看当前版本 + 最近 20 条
    python version.py add 功能 "专题选题" "支持 TOPIC=秦朝 出专题期"
    python version.py add 题库 "补 120 道秦朝题" "来自 XX 素材" --major-stats 120
    python version.py bump major|minor|patch
"""
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, 'changelog.jsonl')
VER = os.path.join(HERE, 'VERSION')

AREAS = ('功能', '题库', '界面', '修复', '文档')


def current():
    try:
        return io.open(VER, encoding='utf-8').read().strip() or '0.0.0'
    except Exception:
        return '0.0.0'


def _save_ver(v):
    tmp = VER + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        f.write(v)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, VER)


def bump(kind='minor'):
    a, b, c = (list(map(int, current().split('.'))) + [0, 0, 0])[:3]
    if kind == 'major':
        a, b, c = a + 1, 0, 0
    elif kind == 'minor':
        b, c = b + 1, 0
    else:
        c += 1
    v = '%d.%d.%d' % (a, b, c)
    _save_ver(v)
    return v


def add(area, title, detail='', files=None, stats=None, kind='patch'):
    """记一条。归档到当日，返回这条记录的完整 dict。"""
    assert area in AREAS, 'area 只能是 %s' % '/'.join(AREAS)
    # kind=None：不升版本，挂当前版本上（同一批改动先 bump 一次，再逐条记）
    rec = {
        'v': bump(kind) if kind else current(),
        'ts': time.strftime('%Y-%m-%d %H:%M'),
        'area': area,
        'title': title.strip(),
        'detail': (detail or '').strip(),
        'files': list(files or []),
        'stats': stats or {},
    }
    with io.open(LOG, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return rec


def all_records():
    if not os.path.exists(LOG):
        return []
    out = []
    for line in io.open(LOG, encoding='utf-8'):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def tail(n=20):
    return all_records()[-n:]


def show(n=20):
    print('当前版本 %s    共 %d 条记录' % (current(), len(all_records())))
    for r in tail(n):
        head = '%-8s %-16s %-4s %s' % (r['v'], r['ts'], r['area'], r['title'])
        print(head)
        if r.get('detail'):
            print('         %s' % r['detail'])
        if r.get('stats'):
            print('         数据：%s' % json.dumps(r['stats'], ensure_ascii=False))


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        show()
    elif args[0] == 'add':
        if len(args) < 3:
            print('用法: python version.py add 功能 "标题" ["说明"]')
            sys.exit(1)
        rec = add(args[1], args[2], args[3] if len(args) > 3 else '')
        print('已记录 %s  %s' % (rec['v'], rec['title']))
    elif args[0] == 'bump':
        print(bump(args[1] if len(args) > 1 else 'minor'))
    elif args[0] == 'json':
        print(json.dumps({'version': current(), 'records': all_records()[-30:]},
                         ensure_ascii=False))
    else:
        print('未知命令：%s' % args[0])
