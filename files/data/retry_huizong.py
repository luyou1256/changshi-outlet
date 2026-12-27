# -*- coding: utf-8 -*-
"""补跑：校验不过的、以及判弃但没说理由的，一道一请求重来一次。

判弃却没理由的那几条，多半是批里错位判掉的（「饺子最初纪念谁」这种明显能用）。
单道重新问，模型要么给出像样理由，要么改判可用。
"""
import io, os, re, json, time, threading
from concurrent.futures import ThreadPoolExecutor
import ai_client
from ai_opts_huizong import SYS, valid, TOPICS, CACHE, BANK

SYS1 = SYS.replace('你要处理一批中文常识问答题', '你要处理一道中文常识问答题')
SYS1 = SYS1.replace('对每道题输出四个字段', '输出四个字段')
SYS1 = SYS1.replace('只输出 JSON 数组，一道题一个元素，i 照抄序号：\n'
                    '[{"i":1,"topic":"历史","opts":["干扰1","干扰2","干扰3"],"expl":"解析","drop":0,"why":""}]',
                    '只输出 JSON 对象，不要任何解释文字：\n'
                    '{"topic":"历史","opts":["干扰1","干扰2","干扰3"],"expl":"解析","drop":0,"why":""}')


def main(workers=4):
    conf = ai_client.load()
    items = json.load(io.open(BANK, encoding='utf-8'))
    done = json.load(io.open(CACHE, encoding='utf-8'))
    todo = []
    for x in items:
        c = done.get(x['id'])
        if c is None or (c.get('drop') and not (c.get('why') or '').strip()):
            todo.append(x)
    print('补 %d 道' % len(todo), flush=True)
    lock = threading.Lock()
    ok = [0]

    def run(q):
        e = q['expl'][:120] if q['expl'] else '（原解析缺失，按常识写一句）'
        user = '1. %s\n   正确答案：%s\n   原解析：%s' % (q['stem'], q['ans'], e)
        for attempt in range(2):
            try:
                txt = ai_client.chat([{'role': 'system', 'content': SYS1},
                                      {'role': 'user', 'content': user}],
                                     conf=conf, temperature=0.4, max_tokens=600, timeout=200)
                m = re.search(r'\{[\s\S]*\}', txt)
                d = json.loads(m.group(0))
                if int(d.get('drop') or 0):
                    with lock:
                        done[q['id']] = {'drop': 1, 'why': str(d.get('why') or '')[:60]}
                    return
                opts = [str(x).strip() for x in (d.get('opts') or [])]
                expl = str(d.get('expl') or '').strip()
                topic = str(d.get('topic') or '').strip()
                if topic not in TOPICS:
                    topic = q['topic']
                if valid(q['ans'], opts, expl):
                    with lock:
                        done[q['id']] = {'opts': opts, 'expl': expl, 'topic': topic}
                        ok[0] += 1
                    return
                return
            except Exception as ex:
                if attempt == 1:
                    print('  失败 %s %s' % (q['stem'][:14], str(ex)[:50]), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, todo))
    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('补上 %d 道，缓存共 %d' % (ok[0], len(done)), flush=True)


if __name__ == '__main__':
    main()
