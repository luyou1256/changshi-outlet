# -*- coding: utf-8 -*-
"""让模型核对诗词题库里的「作者 / 篇名」是否对得上。

为什么要做：这份数据源（chinese-poetry 的唐诗三百首）错得不少——实测有
「白日依山尽」标成朱斌《登楼》（应为王之涣《登鹳雀楼》）、
「少小离家老大回」标成黄拱《还乡偶书》（应为贺知章《回乡偶书》）。
我按名句手改了一批，但 56 首不可能全靠人肉核，让模型过一遍更快。

只让它判「作者和篇名对不对」，不让它改诗句——诗句是数据原文，改错了更麻烦。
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
OUT = os.path.join(HERE, 'poem-check.json')

SYS = '''你是中国古典文学的校对员。给你一句诗（或词）、它所属作品的篇名和作者，
请判断「这句诗 + 篇名 + 作者」这个组合是否正确。

只输出 JSON，不要解释文字：
{"ok": true/false, "author": "正确作者", "title": "正确篇名", "note": "若错误，一句话说明"}

判断标准：
- 按通行版本（教材、中华书局点校本）判断，不采用冷僻异说
- 篇名以最通行的叫法为准（如「送元二使安西」而不是别名「渭城曲」）
- 作者写常用名（如「王维」不写「王摩诘」）
- 拿不准时 ok 给 true，不要改动'''


def ask(poem, conf):
    line = poem['hits'][0] if poem.get('hits') else poem['lines'][0]
    user = '诗句：%s\n篇名：%s\n作者：%s' % (line, poem['title'], poem['author'])
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': user}], conf=conf,
                         temperature=0.1, max_tokens=300)
    m = re.search(r'\{[\s\S]*\}', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:60])
    return json.loads(m.group(0))


def main():
    if not ai_client.ready():
        print('还没配 API Key')
        return
    conf = ai_client.load()

    sys.path.insert(0, HERE)
    import poem_gen
    g = poem_gen.Gen(0)
    poems = g.poems
    print('待核对 %d 首' % len(poems))

    result, lock = {}, threading.Lock()
    stat = {'ok': 0, 'err': 0}

    def work(p):
        key = poem_gen.norm_text(p['lines'][0])[:12]
        try:
            r = ask(p, conf)
            with lock:
                result[key] = dict(line=(p['hits'][0] if p['hits'] else p['lines'][0]),
                                   kind=p['kind'], author_now=p['author'], title_now=p['title'],
                                   ok=bool(r.get('ok', True)),
                                   author=r.get('author') or p['author'],
                                   title=r.get('title') or p['title'],
                                   note=r.get('note') or '')
                stat['ok'] += 1
        except Exception as e:
            with lock:
                stat['err'] += 1
                if stat['err'] <= 3:
                    print('  失败：%s' % str(e)[:80])
        time.sleep(0.3)

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(work, poems))

    json.dump(result, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('完成 %d / 失败 %d -> %s' % (stat['ok'], stat['err'], OUT))

    bad = [v for v in result.values() if not v['ok']]
    print('\n判定有问题的 %d 条：' % len(bad))
    for v in sorted(bad, key=lambda x: x['line']):
        print('  「%s」 %s %s' % (v['line'], v['author_now'], v['title_now']))
        print('     应为 %s %s ｜ %s' % (v['author'], v['title'], v['note']))


if __name__ == '__main__':
    main()
