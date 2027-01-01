# -*- coding: utf-8 -*-
"""给家国小百科的题造三个干扰项 + 一句解析，变成四选一。

跟 ai_options.py 是同一套路子，区别有三点：
- 这批答案大多很短（「渤海」「山海关」「四个」），干扰项要卡得更死，
  长度差超过 2 个字就丢掉重来，否则选项高低不齐、画面难看。
- 数字类答案（「二十三个」「约三百万平方公里」）必须配同类数字，
  不能让「渤海」和「四个」出现在同一道题的选项里。
- 改成一批 6 道一起问。这个接口单次延迟波动很大（6 秒到 90 秒都有），
  一道题一个请求的话 400 多道要跑一个多小时，还会被限流卡死。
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
BANK = os.path.join(HERE, 'jiaguo-bank.json')
CACHE = os.path.join(HERE, 'jiaguo-opts.json')

BATCH = 6
SYS = '''你是中文常识答题节目的命题编辑。下面给你若干道题的题干和正确答案，
请逐道配三个干扰项和一句解析。

干扰项要求：
1 与正确答案同一类别、同一颗粒度（问省给省，问关隘给关隘，问数字给数字，问朝代给朝代）。
2 三个都必须确实错，不能有一个其实答得通。
3 长度接近正确答案（相差不超过 2 个字），不要一个两个字、一个十几个字。
4 三条互不重复，也不要和正确答案重复，不要用「以上都对」「其他」。
5 数字类答案给同类量级的错数（问几个省就给别的小数字，问多少平方公里就给别的面积）。

解析要求：18-34 字，说清为什么是这个答案，不要复述题干，不要写「本题考查」。

只输出 JSON 数组，一道题一个元素，i 照抄输入序号：
[{"i": 1, "opts": ["干扰1", "干扰2", "干扰3"], "expl": "解析"}]'''


# 数字类答案要配同类数字。判「是不是数字答案」不能只看有没有数字汉字——
# 「五星红旗」「三色旗」「百日维新」「五岳」都带汉字数字，但它们不是数量，
# 硬判成数字类会让干扰项对不上类。所以要求「数字后面只剩量词」。
NUM_HEAD = re.compile(r'^约?[0-9一二三四五六七八九十百千万亿两点]+')
UNITS = set('个万千百十亿种亩年岁米公里平方公顷人次条座篇卷部首名天时分钟秒倍度'
            '家所件台艘架颗枚元吨克升方页层字画章节段队支张粒项款集回期届级等号'
            '左右多来万亿')


def is_num(s):
    m = NUM_HEAD.match(s)
    if not m:
        return False
    rest = s[m.end():]
    return all(c in UNITS for c in rest)


def valid(ans, opts, expl):
    if len(opts) != 3 or len(set(opts)) != 3 or ans in opts:
        return False
    a_num = is_num(ans)
    for o in opts:
        if not (1 <= len(o) <= 16):
            return False
        if len(ans) <= 6 and abs(len(o) - len(ans)) > 2:
            return False
        if o in ans or ans in o:
            return False
        if o in ('以上都对', '以上都不对', '不知道', '其他', '都不是'):
            return False
        if a_num != is_num(o):
            return False
    if not (12 <= len(expl) <= 40):
        return False
    if any(k in expl for k in ('本题考查', '本题主要', '本题旨在', '故本题', '综上', '题目问')):
        return False
    return True


def ask_long(batch, conf):
    """一批 6 道输出大概 700 字，max_tokens 给少了会被截断，这里给够。"""
    user = '\n'.join('%d. %s —— 正确答案：%s' % (i, q['stem'], q['ans'])
                     for i, q in enumerate(batch, 1))
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': user}], conf=conf,
                         temperature=0.5, max_tokens=1600, timeout=240)
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:80])
    return json.loads(m.group(0))


def main(workers=4):
    if not ai_client.ready():
        print('还没配 API Key')
        return
    conf = ai_client.load()
    items = json.load(io.open(BANK, encoding='utf-8'))
    done = {}
    if os.path.exists(CACHE):
        done = json.load(io.open(CACHE, encoding='utf-8'))
    todo = [x for x in items if x['id'] not in done]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print('待处理 %d 道 / %d 批（已缓存 %d）' % (len(todo), len(batches), len(done)), flush=True)

    lock = threading.Lock()
    stat = {'ok': 0, 'bad': 0, 'err': 0}
    fin = [0]

    def run(batch):
        for attempt in range(3):
            try:
                rows = ask_long(batch, conf)
                break
            except Exception as e:
                if attempt == 2:
                    with lock:
                        stat['err'] += len(batch)
                        fin[0] += 1
                    if stat['err'] <= 6:
                        print('  失败：%s' % str(e)[:90], flush=True)
                    return
                time.sleep(3 * (attempt + 1))
        got = {int(r.get('i', 0)): r for r in rows if isinstance(r, dict)}
        with lock:
            for i, q in enumerate(batch, 1):
                r = got.get(i)
                if not r:
                    stat['bad'] += 1
                    continue
                opts = [str(x).strip() for x in (r.get('opts') or [])]
                expl = str(r.get('expl') or '').strip()
                if valid(q['ans'], opts, expl):
                    done[q['id']] = {'opts': opts, 'expl': expl}
                    stat['ok'] += 1
                else:
                    stat['bad'] += 1
            fin[0] += 1
            if fin[0] % 5 == 0:
                json.dump(done, io.open(CACHE, 'w', encoding='utf-8'),
                          ensure_ascii=False, indent=1)
                print('  进度 %d/%d 批，成功 %d' % (fin[0], len(batches), stat['ok']), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))

    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n完成：成功 %(ok)d / 校验不过 %(bad)d / 出错 %(err)d' % stat, flush=True)


if __name__ == '__main__':
    main(workers=int(sys.argv[1]) if len(sys.argv) > 1 else 4)
