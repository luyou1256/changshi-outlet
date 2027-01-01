"""给题目打难度：A 简单 / B 中等 / C 偏难 / D 太冷。

为什么不用 pick.difficulty 那套字面启发式：它只看题干和选项的长度，实测一期 20 道里
18 道都判成「简单」——「李白字什么」和「『楚江』指哪条江」在它眼里一模一样。
而这个判断直接决定前三题是什么，判错了观众开局就划走。

所以改成问模型。同一道题只问一次，结果写进 bank-level.json，后面出题直接查缓存。
"""

import io
import json
import os
import re

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'bank-level.json')

SYS = '''你是中文快问快答题目的难度评级员。给你一批四选一题目，判断每道题普通观众能不能答上来。

四级：
A = 基本都知道。看电视剧、上过课本、刷过几条科普视频就能答（名著常识、著名事件、家喻户晓的典故）
B = 听过但容易记混。知道有这么回事，具体答哪个要犹豫（具体官职、在位年数、并称对象、次要人物）
C = 偏难。只有对这个人/这段历史比较熟的人才答得上（细节、具体的第几次、次要著作）
D = 太冷。专门研究的人才答得出，普通人答不上会挫败

判断依据是「普通人的印象」，不是「这个知识点重不重要」。
只输出 JSON 数组，不要解释：[{"i":1,"lv":"A"},{"i":2,"lv":"C"}]
'''


def load_cache():
    if not os.path.exists(CACHE):
        return {}
    try:
        return json.load(io.open(CACHE, encoding='utf-8'))
    except Exception:
        return {}


def save_cache(c):
    tmp = CACHE + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False, indent=0)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, CACHE)


def to_num(lv):
    return {'A': 0, 'B': 1, 'C': 2, 'D': 3}.get((lv or '').strip().upper()[:1], 1)


def annotate(items, batch=24):
    """给一批题标难度，返回 {id: 0/1/2/3}。已缓存的不再问模型。

    items 里每项要有 id 和 stem；opts 有就一起发（选项长度也影响判断）。
    任何异常都退化成空结果，让调用方用启发式兜底——出题不能因为标难度失败就卡住。
    """
    cache = load_cache()
    todo = [x for x in items if x.get('id') and x['id'] not in cache]
    out = {x['id']: to_num(cache[x['id']]) for x in items if x.get('id') in cache}

    conf = dict(ai_client.load())
    # deepseek-flash 会把输出预算全烧在思考上，这个别名不推理
    conf['model'] = 'deepseek-chat'

    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        lines = []
        for j, x in enumerate(chunk, 1):
            opts = x.get('opts') or []
            if opts and isinstance(opts[0], dict):
                opts = [o.get('v') for o in opts]
            lines.append('%d. %s%s' % (j, x['stem'],
                                       ('｜选项：' + ' / '.join(str(o) for o in opts)) if opts else ''))
        try:
            txt = ai_client.chat([{'role': 'system', 'content': SYS},
                                  {'role': 'user', 'content': '\n'.join(lines)}],
                                 conf=conf, temperature=0.1, max_tokens=900,
                                 thinking=False, timeout=90, tag='难度')
            arr = json.loads(re.search(r'\[[\s\S]*\]', txt).group(0))
        except Exception:
            continue
        got = {}
        for r in arr:
            try:
                got[int(r['i'])] = to_num(r['lv'])
            except Exception:
                pass
        for j, x in enumerate(chunk, 1):
            if j in got:
                cache[x['id']] = 'ABCD'[got[j]]
                out[x['id']] = got[j]

    if todo:
        try:
            save_cache(cache)
        except Exception:
            pass
    return out


def apply(items, only_missing=False):
    """就地改写 items 的 diff（0-3）。

    模型标不出来时（没网、没 key、返回乱七八糟）保留原有的启发式值当兜底，
    出题不能因为标难度失败就卡住。

    only_missing=True 时只给没有档位的题补标，已有的不动。
    抽题阶段必须用这个模式：库里按 4:4:2 配好的题，再让模型重标一遍，
    简单题会被抬成中等/困难，最后几题全是困难（用户实测反馈过）。
    """
    pool = [x for x in items if x.get('id')
            and (not only_missing or x.get('diff') is None)]
    levels = annotate(pool)
    for x in items:
        got = levels.get(x.get('id'))
        if got is not None:
            x['diff'] = got
    return items
