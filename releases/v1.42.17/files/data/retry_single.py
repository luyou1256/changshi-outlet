# -*- coding: utf-8 -*-
"""批模式里校验不过的题，改成一道一请求再试一遍。

一批 6 道时模型偶尔会把序号和题干对错位，或者干脆少给一道；
单道问就没有对位问题，代价是慢。
"""
import io, os, re, json, time, threading
from concurrent.futures import ThreadPoolExecutor
import ai_client
from ai_opts_jiaguo import SYS, valid, CACHE, BANK

SYS1 = SYS.replace('下面给你若干道题的题干和正确答案，\n请逐道配三个干扰项和一句解析。',
                   '下面给你一道题的题干和正确答案，请配三个干扰项和一句解析。')
SYS1 = SYS1.replace('只输出 JSON 数组，一道题一个元素，i 照抄输入序号：\n'
                    '[{"i": 1, "opts": ["干扰1", "干扰2", "干扰3"], "expl": "解析"}]',
                    '只输出 JSON 对象，不要解释文字：\n'
                    '{"opts": ["干扰1", "干扰2", "干扰3"], "expl": "解析"}')


def main(workers=4):
    conf = ai_client.load()
    items = json.load(io.open(BANK, encoding='utf-8'))
    done = json.load(io.open(CACHE, encoding='utf-8'))
    todo = [x for x in items if x['id'] not in done]
    print('补 %d 道' % len(todo), flush=True)
    lock = threading.Lock()
    ok = [0]

    def run(q):
        for attempt in range(2):
            try:
                txt = ai_client.chat(
                    [{'role': 'system', 'content': SYS1},
                     {'role': 'user', 'content': '题目：%s\n正确答案：%s' % (q['stem'], q['ans'])}],
                    conf=conf, temperature=0.6, max_tokens=400, timeout=200)
                m = re.search(r'\{[\s\S]*\}', txt)
                d = json.loads(m.group(0))
                opts = [str(x).strip() for x in d.get('opts', [])]
                expl = str(d.get('expl', '')).strip()
                if valid(q['ans'], opts, expl):
                    with lock:
                        done[q['id']] = {'opts': opts, 'expl': expl}
                        ok[0] += 1
                    return
                return
            except Exception as e:
                if attempt == 1:
                    print('  失败 %s %s' % (q['stem'][:14], str(e)[:60]), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, todo))
    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('补上 %d 道，累计 %d' % (ok[0], len(done)), flush=True)


if __name__ == '__main__':
    main()
