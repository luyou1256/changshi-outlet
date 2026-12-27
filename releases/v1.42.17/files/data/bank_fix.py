# -*- coding: utf-8 -*-
"""题库写回层。

页面上采纳的改动（改解析、删坏题）落到这里，`pick.load()` 读题库时盖上去。
下次再抽到同一道题，用的就是改过的版本。

为什么不直接改 unified.json 那些文件：
- 它们是脚本的产物，重跑 merge / import 会把改动整片冲掉；
- 那几个文件从几兆到十几兆，整读整写，中途崩一次就真能写坏。

所以这里做两件事：
1. 覆盖层：只存「改动过的那几条」，不碰题库本体；
2. 原子写入：先写 .tmp，fsync 之后 os.replace —— 要么全新的，要么旧的，不会出现半个文件。
   万一真坏了（断电、手改坏），load 时会把坏文件改名成 .bad-时间戳 留档，然后当成空表继续跑，
   题库本身毫发无损，出片不会因为一个覆盖文件挂掉。
"""
import io
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PATCH = os.path.join(HERE, 'bank-fix.json')      # {id: {expl/stem/ans/opts}}
DROP = os.path.join(HERE, 'bank-drop.json')      # [id, ...]

FIELDS = ('stem', 'ans', 'opts', 'expl')


def _read(path, default):
    if not os.path.exists(path):
        return default
    try:
        with io.open(path, encoding='utf-8') as f:
            d = json.load(f)
        if not isinstance(d, type(default)):
            raise ValueError('类型不对')
        return d
    except Exception:
        # 坏文件留档，不阻塞使用
        try:
            os.replace(path, '%s.bad-%s' % (path, time.strftime('%Y%m%d-%H%M%S')))
        except Exception:
            pass
        return default


def _write(path, obj):
    """原子写：临时文件 → fsync → os.replace。"""
    tmp = path + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_patch():
    d = _read(PATCH, {})
    return {k: v for k, v in d.items() if isinstance(v, dict) and v}


def load_drop():
    return set(x for x in _read(DROP, []) if isinstance(x, str) and x)


def _clean(fields):
    """只收认识的字段，顺手把明显不对的值挡掉。"""
    out = {}
    for k, v in (fields or {}).items():
        if k not in FIELDS:
            continue
        if k == 'opts':
            if isinstance(v, list) and len(v) in (2, 4) and all(str(x).strip() for x in v):
                out['opts'] = [str(x).strip() for x in v]
        elif k == 'ans':
            v = str(v).strip()
            if v in ('A', 'B', 'C', 'D', '正确', '错误'):
                out['ans'] = v
        else:
            v = str(v).strip()
            if v:
                out[k] = v[:200]
    return out


def set_patch(qid, fields):
    """写回一道题。返回这类改动累计有多少条。"""
    qid = str(qid).strip()
    clean = _clean(fields)
    if not qid or not clean:
        return len(load_patch())
    table = load_patch()
    cur = dict(table.get(qid) or {})
    cur.update(clean)
    # 改过答案就得保证答案还在选项里
    if 'opts' in cur and cur.get('ans') in 'ABCD' and len(cur['ans']) == 1:
        i = 'ABCD'.index(cur['ans'])
        if i >= len(cur['opts']):
            raise ValueError('答案 %s 超出选项范围' % cur['ans'])
    table[qid] = cur
    _write(PATCH, table)
    return len(table)


def add_drop(ids):
    ids = [str(x).strip() for x in (ids or []) if str(x).strip()]
    if not ids:
        return len(load_drop())
    cur = load_drop() | set(ids)
    _write(DROP, sorted(cur))
    return len(cur)


def remove_drop(ids):
    ids = set(str(x).strip() for x in (ids or []))
    cur = load_drop() - ids
    _write(DROP, sorted(cur))
    return len(cur)


def undo(qid):
    """撤销：覆盖和拉黑都清掉。"""
    qid = str(qid).strip()
    table = load_patch()
    if qid in table:
        table.pop(qid)
        _write(PATCH, table)
    if qid in load_drop():
        remove_drop([qid])
    return True


def apply(op, jd=None):
    """把覆盖层盖到题目上，顺带滤掉拉黑的题。pick.load() 调用。"""
    drop = load_drop()
    if drop:
        op = [x for x in op if x.get('id') not in drop]
        if jd is not None:
            jd[:] = [x for x in jd if x.get('id') not in drop]
    table = load_patch()
    if table:
        for x in (list(op) + list(jd or [])):
            f = table.get(x.get('id'))
            if not f:
                continue
            if 'stem' in f:
                x['stem'] = f['stem']
            if 'expl' in f:
                x['expl'] = f['expl']
            if 'opts' in f:
                # 选项整组换掉，键按 ABCD 重排；答案如果不是显式给的，默认指 A
                x['opts'] = [{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(f['opts'])]
                if 'ans' not in f:
                    x['ans'] = 'A'
            if 'ans' in f:
                x['ans'] = f['ans']
    return op


def stats():
    return {'patched': len(load_patch()), 'dropped': len(load_drop())}


if __name__ == '__main__':
    print(json.dumps(stats(), ensure_ascii=False))
    p = load_patch()
    for k in list(p)[:5]:
        print(' ', k, p[k])
