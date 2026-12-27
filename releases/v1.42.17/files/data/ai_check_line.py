# -*- coding: utf-8 -*-
"""核对诗句原文用字：数据源里异文很多（「忽如一夜春风来」被存成「忽然」），
卡片上一印出来就是错别字，配音念出来更明显。

只问一句话：这句诗的通行写法是什么。不做解释。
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
OUT = os.path.join(HERE, 'poem-line-check.json')

SYS = '''你是中国古典文学编辑。给你一联诗句，请核对用字是否符合通行版本（教材、中华书局点校本）。

只输出 JSON：
{"ok": true/false, "fixed": "通行写法的这一联（两句，用中文逗号相连，不加句号）"}

要求：
- 只改用字，不改标点和句式
- 若是异文但通行版本一致，ok 给 true
- 拿不准时 ok 给 true，fixed 原样返回
- 不要输出任何解释'''


def ask(line, conf):
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': line}], conf=conf,
                         temperature=0.1, max_tokens=200)
    m = re.search(r'\{[\s\S]*\}', txt)
    if not m:
        raise ValueError('没返回 JSON')
    return json.loads(m.group(0))


def main():
    if not ai_client.ready():
        print('还没配 API Key')
        return
    conf = ai_client.load()
    sys.path.insert(0, HERE)
    import poem_gen
    g = poem_gen.Gen(0)

    # 每首诗取含名句的那一联
    targets = []
    for p in g.poems:
        lines = [poem_gen.bare(l) for l in p['lines']]
        for i in range(0, len(lines) - 1, 2):
            pair = lines[i] + '，' + lines[i + 1]
            if any(poem_gen.norm_text(f) in poem_gen.norm_text(pair) for f in p['hits']):
                targets.append(pair)
                break
    targets = list(dict.fromkeys(targets))
    print('待核对 %d 联' % len(targets))

    result, lock = {}, threading.Lock()
    stat = {'ok': 0, 'err': 0}

    def work(t):
        try:
            r = ask(t, conf)
            with lock:
                result[t] = r
                stat['ok'] += 1
        except Exception as e:
            with lock:
                stat['err'] += 1
                if stat['err'] <= 3:
                    print('  失败 %s' % str(e)[:60])
        time.sleep(0.3)

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(work, targets))

    json.dump(result, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('完成 %d / 失败 %d' % (stat['ok'], stat['err']))

    bad = {k: v for k, v in result.items() if not v.get('ok')}
    print('\n判定用字有问题的 %d 条：' % len(bad))
    for k, v in bad.items():
        print('  库里：%s' % k)
        print('  应为：%s' % v.get('fixed'))


if __name__ == '__main__':
    main()
