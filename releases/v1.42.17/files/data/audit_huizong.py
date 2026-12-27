# -*- coding: utf-8 -*-
"""抽审：这批题的答案和干扰项都是模型给的，随机抽一批让另一个模型挑毛病。

全量审要跑一个多小时，抽 200 条够看出系统性问题了：
答案错、有干扰项也说得通、题干有病句，三类。
"""
import io
import os
import re
import sys
import json
import random
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'huizong-unified.json')
OUT = os.path.join(HERE, 'huizong-audit.json')
BATCH = 8

SYS = '''你是常识题库的审校。逐道检查下面这些单选题，只挑出有问题的，没问题的不要列。

每道题检查三点：
A 标注的正确答案是不是真的对。这条最重要——原素材本身就是语音转写，可能有错。
B 三个干扰项里有没有其实也答得通的。
C 题干有没有病句：半句话、重复词、语音转写留下的错字、看不懂的搭配。

只输出 JSON 数组，只包含有问题的题，没有问题就输出 []：
[{"i": 3, "bad": "wrong_answer|weak_option|bad_stem", "why": "一句话说清哪里不对"}]

没问题的题不要输出。'''


def prompt(batch):
    out = []
    for i, x in enumerate(batch, 1):
        o = {q['k']: q['v'] for q in x['opts']}
        out.append('%d. %s\n   A.%s  B.%s  C.%s  D.%s\n   标注答案：%s.%s' % (
            i, x['stem'], o['A'], o['B'], o['C'], o['D'], x['ans'], o[x['ans']]))
    return '\n'.join(out)


def main(n=200, workers=8):
    conf = ai_client.load()
    items = json.load(io.open(SRC, encoding='utf-8'))
    random.seed(20261122)
    sample = random.sample(items, min(n, len(items)))
    batches = [sample[i:i + BATCH] for i in range(0, len(sample), BATCH)]
    print('抽 %d 道 / %d 批' % (len(sample), len(batches)), flush=True)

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
                                      opt=x['opts']['ABCD'.index(x['ans'])]['v'],
                                      bad=r.get('bad'), why=r.get('why'))
            done[0] += 1
            if done[0] % 5 == 0:
                print('  %d/%d 批，标记 %d 道' % (done[0], len(batches), len(flags)), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))

    json.dump(flags, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n标出 %d 道（抽样 %d）' % (len(flags), len(sample)), flush=True)
    for k, v in flags.items():
        print('  [%s] %s → %s | %s' % (v['bad'], v['stem'][:26], v['opt'], v['why']), flush=True)


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
