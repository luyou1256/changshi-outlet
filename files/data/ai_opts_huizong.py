# -*- coding: utf-8 -*-
"""给汇总题库的每道题：定题材 + 造三个干扰项 + 把长解析压成一句 + 判断能不能上片。

为什么四件事一起做：这批 1100 道，一次调用只做一件事就是 4000 多次请求。
模型读题干的时候顺手就能判题材、配干扰项，边际成本几乎为零。

「能不能上片」这一项是这批数据的关键——原声里混着段子题（消防员不能穿丝袜）、
伪科学题、没有唯一答案的题，靠规则挑不出来，只能让模型判。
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
BANK = os.path.join(HERE, 'huizong-bank.json')
CACHE = os.path.join(HERE, 'huizong-opts.json')
BATCH = 6

TOPICS = ('历史', '国情', '地理', '文化', '诗词', '古文', '科学', '生活', '法律', '常识')

SYS = '''你要处理一批中文常识问答题：给每题定题材、配三个干扰项、把长解析压成一句、判断能不能上短视频。

对每道题输出四个字段：

topic（只能取这些值之一）：历史 国情 地理 文化 诗词 古文 科学 生活 法律 常识
  - 抗日战争、长征、朝代、历史人物事迹 → 历史
  - 宪法、国旗国歌、国家机构、共青团少先队、人民币、"之父"、国家象征 → 国情
  - 省份城市、山川河湖、世界地理 → 地理
  - 成语俗语、传统节日、称谓、四大名著、非遗 → 文化
  - 古诗整句、名句接续、诗词作者 → 诗词；文言典籍、古文作者 → 古文
  - 动植物、人体、物理化学 → 科学；消防用电饮食安全 → 生活；法律条文 → 法律

opts：三个干扰项
  1 与正确答案同一类别同一颗粒度（问年给年，问人给人，问省给省）
  2 三个都必须确实错，不能有一个也答得通
  3 长度接近正确答案（相差不超过 2 字）
  4 互不重复，也不等于正确答案，不用「以上都对」

expl：从原解析里压出一句 18-34 字的大白话，直接讲为什么是这个答案。
  不许编原解析里没有的事实，不要写「本题考查」。

drop：这道题不适合上短视频就填 1，适合填 0。下面这些情况填 1：
  - 没有唯一正确答案，或者答案是段子、玩笑（比如「消防员灭火不能穿什么→丝袜」）
  - 答案本身不可信、是伪科学
  - 必须看图、看字形才能答（配音念不出区别）
  - 答案是某个具体金额、职务、年度数据，过一阵就变
  - 题干读不通，或者答案跟题干对不上

只输出 JSON 数组，一道题一个元素，i 照抄序号：
[{"i":1,"topic":"历史","opts":["干扰1","干扰2","干扰3"],"expl":"解析","drop":0,"why":""}]'''


def is_num(s):
    head = re.match(r'^约?[0-9一二三四五六七八九十百千万亿两点]+', s)
    if not head:
        return False
    # 角、分是钱；小是把「小时」拆开用；其余是常见量词
    units = set('个万千百十亿种亩年岁米公里平方公顷人次条座篇卷部首名天时分钟秒倍度'
                '家所件台艘架颗枚元角吨克升方页层字画章节段队支张粒项款集回期届级等号'
                '左右多来万亿小周月')
    return all(c in units for c in s[head.end():])


def valid(ans, opts, expl):
    if len(opts) != 3 or len(set(opts)) != 3 or ans in opts:
        return False
    a_num = is_num(ans)
    for o in opts:
        if not (1 <= len(o) <= 16):
            return False
        if len(ans) <= 6 and abs(len(o) - len(ans)) > 2:
            return False
        # 「4」和「4种」这种包含关系容易让观众觉得两个都对；
        # 但「汉书」和「后汉书」、「宋体」和「仿宋体」是不同的东西，不能一刀切
        if a_num and is_num(o) and (o in ans or ans in o):
            return False
        if o in ('以上都对', '以上都不对', '不知道', '其他', '都不是'):
            return False
        if a_num != is_num(o):
            return False
    if not (12 <= len(expl) <= 40):
        return False
    if any(k in expl for k in ('本题考查', '本题主要', '本题旨在', '故本题', '综上')):
        return False
    return True


def ask(batch, conf):
    user = []
    for i, q in enumerate(batch, 1):
        e = q['expl'][:120] if q['expl'] else '（原解析缺失，按常识写一句）'
        user.append('%d. %s\n   正确答案：%s\n   原解析：%s' % (i, q['stem'], q['ans'], e))
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': '\n'.join(user)}],
                         conf=conf, temperature=0.4, max_tokens=1800, timeout=260)
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:100])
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
    stat = {'ok': 0, 'bad': 0, 'drop': 0, 'err': 0}
    fin = [0]

    def run(b):
        for attempt in range(3):
            try:
                rows = ask(b, conf)
                break
            except Exception as e:
                if attempt == 2:
                    with lock:
                        stat['err'] += len(b)
                        fin[0] += 1
                    if stat['err'] <= 6:
                        print('  批失败：%s' % str(e)[:90], flush=True)
                    return
                time.sleep(3 * (attempt + 1))
        got = {int(r.get('i', 0)): r for r in rows if isinstance(r, dict)}
        with lock:
            for i, q in enumerate(b, 1):
                r = got.get(i)
                if not r:
                    stat['bad'] += 1
                    continue
                if int(r.get('drop') or 0):
                    done[q['id']] = {'drop': 1, 'why': str(r.get('why') or '')[:60]}
                    stat['drop'] += 1
                    continue
                opts = [str(x).strip() for x in (r.get('opts') or [])]
                expl = str(r.get('expl') or '').strip()
                topic = str(r.get('topic') or '').strip()
                if topic not in TOPICS:
                    topic = q['topic']
                if valid(q['ans'], opts, expl):
                    done[q['id']] = {'opts': opts, 'expl': expl, 'topic': topic}
                    stat['ok'] += 1
                else:
                    stat['bad'] += 1
            fin[0] += 1
            if fin[0] % 5 == 0:
                json.dump(done, io.open(CACHE, 'w', encoding='utf-8'),
                          ensure_ascii=False, indent=1)
                print('  进度 %d/%d 批，成功 %d，判弃 %d'
                      % (fin[0], len(batches), stat['ok'], stat['drop']), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))

    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n完成：成功 %(ok)d / 校验不过 %(bad)d / 判弃 %(drop)d / 出错 %(err)d' % stat, flush=True)


if __name__ == '__main__':
    main(workers=int(sys.argv[1]) if len(sys.argv) > 1 else 4)
