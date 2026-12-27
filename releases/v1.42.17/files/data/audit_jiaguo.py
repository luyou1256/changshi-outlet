# -*- coding: utf-8 -*-
"""家国小百科入库前的终审：这批题的答案和干扰项都是模型给的，需要过一遍。

查三件事：
1 标注的答案是不是真的对（ASR 原声里就有错的，比如「彭城→深圳」）
2 有没有哪个干扰项其实也答得通（问「最大的湖泊」，干扰项里放了「青海湖」那种）
3 题干有没有病句（ASR 拼出来的半句、重复词）

一批 8 道一起问，比一道一请求快一个数量级；结果写 jiaguo-audit.json，
只标不改，人工看 flags。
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
SRC = os.path.join(HERE, 'jiaguo-unified.json')
OUT = os.path.join(HERE, 'jiaguo-audit.json')
BATCH = 8

SYS = '''你是常识题库的审校。逐道检查下面这些单选题，只挑出有问题的，没问题的不要列。

每道题检查三点：
A 标注的正确答案是不是真的对。这条最重要——视频原声就有念错的。
B 三个干扰项里有没有其实也答得通的。只要有一个也算（比如问「我国最大的湖泊」，
  选项里出现「青海湖」以外的另一个真·大湖不算错，但出现另一个也对得上的答案就算）。
C 题干有没有病句：半句话、重复词、看不懂的搭配。

只输出 JSON 数组，只包含有问题的题，没有问题就输出 []：
[{"i": 3, "bad": "wrong_answer|weak_option|bad_stem", "why": "一句话说清哪里不对"}]

bad 取值：
  wrong_answer —— 标注的答案本身错了
  weak_option —— 有干扰项其实也说得通
  bad_stem —— 题干有病句
没问题的题不要输出。'''


def prompt(batch):
    out = []
    for i, x in enumerate(batch, 1):
        o = {q['k']: q['v'] for q in x['opts']}
        out.append('%d. %s\n   A.%s  B.%s  C.%s  D.%s\n   标注答案：%s.%s' % (
            i, x['stem'], o['A'], o['B'], o['C'], o['D'], x['ans'], o[x['ans']]))
    return '\n'.join(out)


def main(workers=4):
    conf = ai_client.load()
    items = json.load(io.open(SRC, encoding='utf-8'))
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print('审 %d 道 / %d 批' % (len(items), len(batches)), flush=True)

    flags, lock = {}, threading.Lock()
    done = [0]

    def run(b):
        for attempt in range(3):
            try:
                txt = ai_client.chat([{'role': 'system', 'content': SYS},
                                      {'role': 'user', 'content': prompt(b)}],
                                     conf=conf, temperature=0.1, max_tokens=1200, timeout=240)
                m = re.search(r'\[[\s\S]*\]', txt)
                rows = json.loads(m.group(0)) if m else []
                break
            except Exception as e:
                if attempt == 2:
                    with lock:
                        print('  批失败：%s' % str(e)[:80], flush=True)
                    return
                time.sleep(3 * (attempt + 1))
        with lock:
            for r in rows:
                try:
                    i = int(r.get('i', 0))
                except Exception:
                    continue
                if not (1 <= i <= len(b)):
                    continue
                x = b[i - 1]
                flags[x['id']] = dict(stem=x['stem'], ans=x['ans'],
                                      opts=[q['v'] for q in x['opts']],
                                      bad=r.get('bad'), why=r.get('why'))
            done[0] += 1
            if done[0] % 5 == 0:
                print('  %d/%d 批，已标记 %d 道' % (done[0], len(batches), len(flags)), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))

    json.dump(flags, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n标出 %d 道' % len(flags), flush=True)
    for k, v in flags.items():
        print('  [%s] %s → %s | %s' % (v['bad'], v['stem'][:26], v['ans'], v['why']), flush=True)


if __name__ == '__main__':
    main()
