# -*- coding: utf-8 -*-
"""出题口味档案。

用户每改一道题，就说明某类题不合口味。把改动记下来、归纳成规则，
出题前先读一遍，下次就不必重新猜。规则越攒越准，这是这个文件的全部意义。

两类数据：
  taste-log.jsonl   逐条改动流水（只追加，不覆盖）
  taste-rules.json  归纳出来的规则（可程序检查 / 只能人工判断两类）

用法：
    python taste.py --stats        看统计与现有规则
    python taste.py --check "题干"  给出题做体检，看是否踩了规则
"""

from __future__ import annotations

import io
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, 'taste-log.jsonl')
RULES = os.path.join(HERE, 'taste-rules.json')

# 规则来源：有的能从题干直接查出来（regex / words），有的只能人判断（manual）。
# 新规则先记成 manual，攒够样本再想办法自动化。
DEFAULT_RULES = [
    {'id': 'R001', 'rule': '一题只考一个点，别把两件事合在一道题里',
     'detect': 'manual', 'src': '第1题「字」和「号」合并被要求拆开'},
    {'id': 'R002', 'rule': '题干里不出现「大约/左右/可能/大概/差不多」这类不确定词',
     'detect': 'regex', 'pattern': '大约|左右|可能|大概|差不多|或是|约莫',
     'src': '「李白流传下来的诗大约有多少首」'},
    {'id': 'R003', 'rule': '题干不用「死」字，换「享年/终老/去世/卒于」等说法',
     'detect': 'regex', 'pattern': '死',
     'src': '「什么时候死」「哪年死」改成「享年多少岁」'},
    {'id': 'R004', 'rule': '不用具体年份、年代区间做考点，改问「多少岁」「有没有」',
     'detect': 'regex', 'pattern': r'哪一年|哪年|[0-9]{3,4}\s*[年—~\-–]\s*[0-9]{3,4}',
     'src': '「李白生卒年 701—762」被判太难'},
    {'id': 'R005', 'rule': '不考「待了几年/住了多久」这类没有记忆锚点的细节',
     'detect': 'regex', 'pattern': '待了|待过|停留了|住了几|几年',
     'src': '「李白在长安待了几年」被判冷门'},
]


def load_rules():
    if os.path.exists(RULES):
        try:
            return json.load(io.open(RULES, encoding='utf-8'))
        except Exception:
            pass
    return DEFAULT_RULES


def save_rules(rules):
    json.dump(rules, io.open(RULES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def log(item, origin, action, result=None, note='', batch=''):
    """记一条改动。action: keep / rewrite / split / drop / add"""
    rec = {
        'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
        'batch': batch,
        'item': item,
        'origin': origin,
        'action': action,
        'result': result or [],
        'note': note,
    }
    with io.open(LOG, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return rec


def load_log():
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


def check(stem, opts=None):
    """给出题做体检，返回命中的规则列表。出题后、入库前调用。

    引号里引用的是原句（诗句、名言），不该受措辞规则约束——
    「生当作人杰，死亦为鬼雄」里的「死」是李清照写的，不是我们说的。
    所以检测前先把引号内容剥掉。
    """
    hits = []
    bare = re.sub(r'[「『“"][^」』”"]*[」』”"]', '', stem or '')
    for r in load_rules():
        kind = r.get('detect')
        if kind == 'regex' and r.get('pattern'):
            if re.search(r['pattern'], bare):
                hits.append(r)
        elif kind == 'words':
            for w in r.get('words') or []:
                if w in bare:
                    hits.append(r)
                    break
        elif kind == 'opts':
            for o in (opts or []):
                for w in r.get('words') or []:
                    if w in o:
                        hits.append(r)
                        break
    return hits


def prompt_block():
    """把规则拼成一段话，塞进出题的 prompt 里。"""
    lines = ['出题硬约束（来自用户历史修改，必须遵守）：']
    for r in load_rules():
        lines.append('- ' + r['rule'])
    return '\n'.join(lines)


def stats():
    rows = load_log()
    if not rows:
        return {'total': 0}
    from collections import Counter
    act = Counter(r['action'] for r in rows)
    batch = Counter(r.get('batch') or '-' for r in rows)
    notes = Counter((r.get('note') or '').strip() for r in rows if r.get('note'))
    dup = sum(1 for v in notes.values() if v > 1)
    accepted = act.get('keep', 0)
    total = len(rows)
    return {
        'total': total,
        'by_action': dict(act),
        'by_batch': dict(batch),
        'accept_rate': round(accepted / total, 3) if total else 0,
        'repeated_reasons': dup,
        'top_notes': notes.most_common(6),
    }


def main():
    import sys
    args = sys.argv[1:]
    if '--check' in args:
        i = args.index('--check')
        stem = args[i + 1] if i + 1 < len(args) else ''
        hits = check(stem)
        if not hits:
            print('通过，没踩已知规则')
        else:
            print('命中 %d 条：' % len(hits))
            for r in hits:
                print('  [%s] %s' % (r['id'], r['rule']))
        return
    s = stats()
    print(json.dumps(s, ensure_ascii=False, indent=1))
    print('\n现有规则 %d 条：' % len(load_rules()))
    for r in load_rules():
        kind = {'regex': '可自动查', 'words': '可自动查', 'manual': '需人工'}[r.get('detect', 'manual')]
        print('  [%s] %-40s (%s)' % (r['id'], r['rule'], kind))


if __name__ == '__main__':
    main()
