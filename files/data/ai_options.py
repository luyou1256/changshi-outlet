# -*- coding: utf-8 -*-
"""给「题干 + 唯一答案」的题批量造三个干扰项，变成四选一。

为什么不用规则：试过从同题材题库里随机取另外三条答案当干扰项，结果问「什么职业」
选项里蹦出「奥利佛、签证、孝」——因为 1392 道题里只有 20% 能靠关键词识别出
"本题在问什么类别"，剩下 80% 规则根本不知道该配什么。

所以必须让模型读题干，按题干问的那个「槽」配同类选项：
问颜色就只能给颜色，问朝代就只能给朝代，还要保证三个干扰项都确实错。

产出写 `opts_ai` 字段，不覆盖任何原有内容；校验不过的丢弃，出片时回落到不生成。
"""
import io
import os
import re
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, 'mh-bank.json')
CACHE = os.path.join(HERE, 'opts_cache.json')

SYS = '''你是中文常识题的命题编辑。给你一道题和它的正确答案，请生成三个干扰项和一句解析。

干扰项的硬性要求：
1. 必须与正确答案属于同一类别（问颜色给颜色，问朝代给朝代，问城市给城市）
2. 必须确实错误——不能有任何一个是可能正确的
3. 长度与正确答案接近，不要一个两个字、一个十几个字
4. 不要用"以上都对""不知道""其他"这类废选项
5. 三条互不重复，也不要与正确答案重复

解析要求：18-34 字，说清"为什么是它"，不要复述题干，不要写"本题考查"。

只输出 JSON，不要任何解释文字，格式：
{"opts": ["干扰1", "干扰2", "干扰3"], "expl": "解析"}'''


def valid(q, opts, expl):
    a = q['ans']
    if len(opts) != 3:
        return False
    if len(set(opts)) != 3 or a in opts:
        return False
    for o in opts:
        if not (1 <= len(o) <= 20):
            return False
        if len(o) > len(a) + 8 or len(o) < len(a) - 6:
            return False
        # 「4种」和「4」这种包含关系容易看起来一样，要拦。但只在短的那边
        # ≤4 字时拦：长答案里的子串往往是正当的形近干扰项——「I型肺泡细胞」
        # 是「II型肺泡细胞」的子串，观众一眼能分辨，却会被整批判废
        # （2026-12-05 实测肺泡题连跑 3 次全被这条挡掉）。
        if (o in a or a in o) and min(len(o), len(a)) <= 4:
            return False
        if o in ('以上都对', '以上都不对', '不知道', '其他'):
            return False
    if not (12 <= len(expl) <= 46):
        return False
    if any(k in expl for k in ('本题考查', '本题主要', '本题旨在', '故本题', '综上')):
        return False
    return True


def ask(q, conf):
    user = '题目：%s\n正确答案：%s' % (q['stem'], q['ans'])
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': user}], conf=conf,
                         temperature=0.4, max_tokens=400)
    m = re.search(r'\{[\s\S]*\}', txt)
    if not m:
        raise ValueError('模型没返回 JSON：%s' % txt[:80])
    d = json.loads(m.group(0))
    opts = [str(x).strip() for x in d.get('opts', [])]
    expl = str(d.get('expl', '')).strip()
    return opts, expl


def main(limit=None, workers=4):
    if not ai_client.ready():
        print('还没配 API Key。网页右侧「设置」里填好再跑，或者设 OPENAI_API_KEY 环境变量。')
        return
    conf = ai_client.load()

    items = json.load(io.open(BANK, encoding='utf-8'))
    done = {}
    if os.path.exists(CACHE):
        done = json.load(io.open(CACHE, encoding='utf-8'))
    todo = [x for x in items if x['id'] not in done]
    if limit:
        todo = todo[:limit]
    print('待处理 %d 道（已缓存 %d）' % (len(todo), len(done)))

    lock = threading.Lock()
    stat = {'ok': 0, 'bad': 0, 'err': 0}

    def work(q):
        try:
            opts, expl = ask(q, conf)
            if not valid(q, opts, expl):
                with lock:
                    stat['bad'] += 1
                return
            with lock:
                done[q['id']] = {'opts': opts, 'expl': expl}
                stat['ok'] += 1
                if stat['ok'] % 20 == 0:
                    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'),
                              ensure_ascii=False, indent=1)
                    print('  已生成 %d' % stat['ok'])
        except Exception as e:
            with lock:
                stat['err'] += 1
            if stat['err'] <= 3:
                print('  失败：%s' % str(e)[:100])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(work, todo))

    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n完成：成功 %(ok)d / 校验不过 %(bad)d / 出错 %(err)d' % stat)

    # 回写题库
    for x in items:
        c = done.get(x['id'])
        if c:
            x['opts_ai'] = c['opts']
            x['expl_ai'] = c['expl']
    json.dump(items, io.open(BANK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已回写 %s' % BANK)


if __name__ == '__main__':
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else None
    main(limit=n)
