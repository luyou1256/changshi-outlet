# -*- coding: utf-8 -*-
"""重写诗词题的解析：出处 + 原句，别再去解释干扰项。

原来的解析是照着「为什么别的选项不对」写的，比如：
  月亮照在松林里，泉水在石头上流动。浣女是下一联。渔火是《枫桥夜泊》。
观众要的是「这句诗是哪首、原句是什么」，而不是听你逐个点评错误选项。

改成固定形态：
  唐·王维《山居秋暝》：明月松间照，清泉石上流。
产出写 expl-fix.json（id → 解析），由 pick.load() 覆盖，
不动原题库文件——重新生成题库也不会把改动冲掉。
"""
import io
import os
import re
import sys
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'expl-fix.json')
BATCH = 6

SRC = ('k12-unified.json', 'poem-unified.json', 'huizong-unified.json', 'unified.json',
       'mh-unified.json', 'classics-unified.json')

SYS = '''你是语文题库的编辑，给诗词题写一句放卡片上的解析。

写法只有一种：**出处 + 原句**。
- 出处要写全：朝代 + 作者 + 篇名，形如「唐·王维《山居秋暝》」
- 如果题目问的是下一句/上一句/补全，后面直接接原句：「唐·王维《山居秋暝》：明月松间照，清泉石上流。」
- 如果题目问作者、篇名、手法、情感，就写「此诗为唐·杜甫《绝句》，写春日江山」这类
- 18-40 字

禁止：
- 不要解释错误选项（不要写「某某是《XX》里的句子」）
- 不要提选项字母、不要写「本题考查」「故选」
- 不确定出处就不要编，输出 {"i": 序号, "skip": 1}

只输出 JSON 数组，一道题一个元素：
[{"i":1,"expl":"唐·王维《山居秋暝》：明月松间照，清泉石上流。"}]'''


def norm(s):
    return re.sub(r'[^\u4e00-\u9fa5]', '', s or '')


def need_fix(x):
    e = x.get('expl') or ''
    if '《' not in e:
        return True
    if re.search(r'(是下一联|是上一联|另一句|不要只看|不是仅仅|别记成)', e):
        return True
    if re.search(r'是《[^》]+》[里中]的', e):
        return True
    if '选项' in e or re.search(r'\b[ABCD]\b', e):
        return True
    # 解析里点到第二首诗，基本就是在逐个点评错误选项
    if len(re.findall(r'《[^》]+》', e)) >= 2:
        return True
    if '也是《' in e or '不是《' in e:
        return True
    return False


def load_items():
    seen, out = set(), []
    for f in SRC:
        p = os.path.join(HERE, f)
        if not os.path.exists(p):
            continue
        for x in json.load(io.open(p, encoding='utf-8')):
            if x.get('topic') != '诗词' or x['id'] in seen:
                continue
            seen.add(x['id'])
            opts = [o['v'] for o in x.get('opts') or []]
            at = opts['ABCD'.index(x['ans'])] if len(opts) == 4 and x['ans'] in 'ABCD' else ''
            out.append(dict(id=x['id'], stem=x['stem'], ans=at, expl=x.get('expl') or ''))
    return out


def ask(batch, conf):
    lines = []
    for i, q in enumerate(batch, 1):
        lines.append('%d. %s\n   正确答案：%s\n   原解析：%s'
                     % (i, q['stem'], q['ans'], (q['expl'] or '')[:80] or '（空）'))
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': '\n'.join(lines)}],
                         conf=conf, temperature=0.3, max_tokens=1400, timeout=240)
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:80])
    return json.loads(m.group(0))


def ok(q, expl):
    if not expl or len(expl) < 12 or len(expl) > 48:
        return False
    if '《' not in expl or '》' not in expl:
        return False
    if re.search(r'(本题考查|选项|故选)', expl):
        return False
    # 接句题：解析里必须出现答案那一句，否则说明出处写错了
    if re.search(r'(下一句|上一句|接上|补全)', q['stem']):
        if norm(q['ans']) and norm(q['ans']) not in norm(expl):
            return False
    return True


def main(workers=5, limit=None):
    conf = ai_client.load()
    items = load_items()
    todo = [x for x in items if need_fix(x)]
    if limit:
        todo = todo[:limit]
    done = {}
    if os.path.exists(OUT):
        done = json.load(io.open(OUT, encoding='utf-8'))
    todo = [x for x in todo if x['id'] not in done]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print('诗词题 %d 道，待重写 %d 道 / %d 批（已有 %d）'
          % (len(items), len(todo), len(batches), len(done)), flush=True)

    lock = threading.Lock()
    stat = {'ok': 0, 'skip': 0, 'bad': 0}
    fin = [0]

    def run(b):
        for attempt in range(3):
            try:
                rows = ask(b, conf)
                break
            except Exception as e:
                if attempt == 2:
                    with lock:
                        fin[0] += 1
                    print('  批失败：%s' % str(e)[:70], flush=True)
                    return
                time.sleep(3 * (attempt + 1))
        got = {int(r.get('i', 0)): r for r in rows if isinstance(r, dict)}
        with lock:
            for i, q in enumerate(b, 1):
                r = got.get(i)
                if not r or int(r.get('skip') or 0):
                    stat['skip'] += 1
                    continue
                expl = str(r.get('expl') or '').strip()
                if ok(q, expl):
                    done[q['id']] = expl
                    stat['ok'] += 1
                else:
                    stat['bad'] += 1
                    if stat['bad'] <= 8:
                        print('  不合规 %s → %s' % (q['stem'][:16], expl[:40]), flush=True)
            fin[0] += 1
            if fin[0] % 5 == 0:
                json.dump(done, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                print('  %d/%d 批，成功 %d' % (fin[0], len(batches), stat['ok']), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))

    json.dump(done, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n完成：成功 %(ok)d / 跳过 %(skip)d / 不合规 %(bad)d' % stat, flush=True)
    for k, v in list(done.items())[:6]:
        print('  %s → %s' % (k, v))


if __name__ == '__main__':
    main(limit=int(sys.argv[1]) if len(sys.argv) > 1 else None)
