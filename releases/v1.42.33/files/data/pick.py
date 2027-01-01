# -*- coding: utf-8 -*-
"""选出一期的题：题数可配，按难度配比，选项不过长，题干必须完整。"""
import os, json, io, random, re, collections, time
import bank_fix

HERE = os.path.dirname(os.path.abspath(__file__))

PER_EPISODE = int(os.environ.get('COUNT', '5'))     # 本期题数，默认 5
JUDGE_RATIO = 0.35                                   # 判断题占比
# 2026-12-01：排重从「最近 N 期」改成「最近 N 天」。
# 原来 AVOID_LAST=3 是 3 期——一天出一期就是 3 天，一天出三期就只剩 1 天，
# 同样写 3 含义完全不同。按天数更符合直觉，也对得上用户说的「过一个月可以放回来」。
AVOID_DAYS = 30        # 这么多天内出过的题不复用
AVOID_TOPIC_MIN = 8    # 主题题池少于这个数就别做了（沿用原来 TOPIC_MIN 的口径）
OLD_RATIO = 0.30       # 超过 AVOID_DAYS 的老题，最多占一期的三成
MAX_OPT = 10          # 选项超过这个字数就不要了
MAX_STEM = 40

CATEGORY = os.environ.get('CATEGORY', '综合')
CAT_MAP = {
    '生活常识': ['科技常识', '生活'],
    '人文历史': ['人文常识'],
    '法律经济': ['法律常识', '经济常识', '法律'],
    '地理国情': ['地理国情'],
    '时政': ['时事政治', '新思想', '马克思主义', '毛中特'],
    '音乐': ['音乐'],
    '诗词': ['诗词', '古文'],
    '世界之最': ['常识'],
    '历史': ['历史'],
    '地理': ['地理'],
    '物理': ['物理'],
    '科学': ['科学', '生物', '化学'],
    # 视频题库（家国小百科 + 汇总文案）：国情＝国家制度／宪法／科技成就，
    # 文化＝节气／非遗／民俗，生活＝消防用电饮食安全
    '国情': ['国情'],
    '文化': ['文化'],
    '生活': ['生活'],
    '家国小百科': ['地理', '历史', '国情', '文化'],
}

# 只从某几个来源出题。「家国小百科」如果按题材筛，历史会被 K12 那 400 道淹掉，
# 从视频里扒来的题一期只能露两三道，所以这一类直接按来源锁死。
SRC_ONLY = {'家国小百科': ('家国', '合集', '补充')}

# 专题：TOPIC=秦朝 就只从这个实体下抽题。标签来自 tag_bank.py 的 bank-tags.json。
TOPIC = (os.environ.get('TOPIC') or '').strip()
TOPIC_MODE = (os.environ.get('TOPIC_MODE') or 'auto').strip()   # auto / pure / mix
# 补题时指定只要哪几档（easy / mid / hard）。删掉一道简单题就只补简单的，
# 不用管它原来是第几题、考什么题材。
_BAND_VAL = {'easy': 0, 'mid': 1, 'hard': 2}
BANDS = [b for b in (os.environ.get('BANDS') or '').split(',') if b in _BAND_VAL]
# 关键词补题：只要题干/解析/选项里提到这些词的题
KW = [k.strip() for k in (os.environ.get('KW') or '').split(',') if k.strip()]
# 限定标签（2026-12-25 用户要的）：填了就从打了这个标签的题里抽，
# 主题只用来做封面/开头语/文案，不再拿主题去扩池子。
# 多个标签用逗号或顿号隔开，命中任意一个就算（标签名或它所属的一级分类都认）。
TAG_FILTER = [t.strip() for t in (os.environ.get('TAG_FILTER') or '')
              .replace('，', ',').replace('、', ',').split(',') if t.strip()]
BAND_SET = {_BAND_VAL[b] for b in BANDS}
TOPIC_MIN = 8        # 少于 8 道就别做专题了，凑不出一期
TOPIC_MIX_CAP = 0.4  # 混排时通用题最多占四成
EASY_HEAD = 3        # 开篇必须有几道简单题，否则观众前三秒就走


ALIAS_CACHE = os.path.join(HERE, '_topic_alias.json')
TOPIC_AI_MIN = 30        # 字面匹配少于这么多道，才值得问一次模型
# 但问模型有副作用：它会把主题映射到更大的分类上，「太阳系之最」被映射成
# 「天文/宇宙」，宇宙之最的题就混进了太阳系专场（2026-12-12 踩过）。
# 所以再加一条下限：字面够出一期（PER_EPISODE 道）就不要再问，宁可少而准。
# 20 道的太阳系专题就是这么被带脏的——20 < 30 触发映射，实际 20 道够出两期。


def _alias_cache():
    try:
        return json.load(io.open(ALIAS_CACHE, encoding='utf-8'))
    except Exception:
        return {}


def ai_aliases(name, pool=None):
    """把用户输入的主题映射到题库里真实存在的分类/标签上。

    字面匹配覆盖不到同义说法，差得很远：
      「唐代」只匹配到 14 道，而「唐朝」有 83 道
      「中国第一」11 道，库里对应的其实是「之最」那一类
      「古代诗人」2 道，「诗人」34 道
    让模型从题库现有的词表里挑相关项，再拿这些词去匹配。

    结果存 _topic_alias.json：同一个主题只问一次，之后秒回。
    模型不可用 / 超时 / 返回不对，一律返回空列表，退回纯字面匹配。
    """
    key = (name or '').strip()
    if not key:
        return []
    cache = _alias_cache()
    if key in cache:
        return cache[key]
    try:
        import ai_client
        if not ai_client.ready():
            return []
        import collections
        import dedup
        # pool 没传时用全量题库兜底。原来直接 pool or [] 会得到空分类列表，
        # prompt 里「题库分类：」后面一片空白，模型只会回空数组。
        rows = pool if pool else dedup.load_bank()
        tops = [k for k, _ in collections.Counter(
            x.get('topic') for x in rows if x.get('topic')).most_common(40)]
        tags = [k for k, _ in collections.Counter(
            e for v in __import__('tag_bank').load_tags().values() for e in v
        ).most_common(200)]
        if not tops:
            return []
        prompt = (
            '题库分类：%s\n\n题库标签：%s\n\n'
            '用户输入主题：「%s」\n\n'
            '从上面两个列表里，选出与「%s」对应的词。只要这三种关系：\n'
            '1. 同义或俗称（唐代→唐朝，纪录→之最，古代诗人→诗人）\n'
            '2. 更具体的子类（四大名著→西游记、水浒传；古典音乐→音乐、京剧）\n'
            '3. 主题直接指向的词（中国第一→中国之最）\n'
            '不要选更大的上位分类——比如主题是「中国第一」时，别给「中国」「国情」；'
            '主题是「四大名著」时，别给「文学」。上位词会把不相干的题全带进来。\n'
            '最多 5 个，只能从列表里挑，没有相关的就返回空数组。\n'
            '只输出 JSON：{"tags":[]}'
            % ('、'.join(tops), '、'.join(tags), key, key))
        # 模型偶尔回空数组（同一个「中国第一」，一次给了三个词、一次一个都没有），
        # 空结果重试一次，还空就认了。max_tokens 要给足：deepseek-flash 有推理链，
        # 200 会被思考吃光，直接返回空字符串。
        out = []
        for _ in range(2):
            txt = ai_client.chat([{'role': 'user', 'content': prompt}],
                                 temperature=0.1, max_tokens=1200, timeout=90,
                                 tag='主题映射')
            m = re.search(r'\{[\s\S]*\}', txt or '')
            got = json.loads(m.group(0)).get('tags') if m else []
            out = [str(x).strip() for x in (got or [])
                   if str(x).strip() and str(x).strip() != key][:5]
            if out:
                break
        # 不做数量截断，靠下面的「泛词过滤」保精度：模型给「中国第一」时带了
        # 「中国」「国情」，这两个词各带 540 / 365 道题进来，抽出来全是泛国情题。
        # 而「四大名著」给的 三国65/西游14/红楼13/水浒7 都该留，砍到前 3 个反而会丢掉水浒。
        cache[key] = out
        try:
            json.dump(cache, io.open(ALIAS_CACHE, 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
        except Exception:
            pass
        if out:
            print('  主题映射：「%s」→ %s' % (key, '、'.join(out)))
        return out
    except Exception:
        return []


def _literal_ids(name, pool=None):
    """字面匹配：标签、题干、topic 字段三选一。"""
    import tag_bank
    tags = tag_bank.load_tags()
    ids = {k for k, v in tags.items() if name in v}
    if pool and name:
        for x in pool:
            if name in (x.get('stem') or ''):
                ids.add(x.get('id'))
            elif name in (x.get('topic') or ''):
                ids.add(x.get('id'))
    return ids


def tag_ids(names):
    """只认 bank-tags.json 里的标签：标签名命中，或者它所属的一级分类命中。

    不走模型扩词——限定标签要的就是「精准出这一批」，扩了就不准了。
    """
    import tag_bank
    tags = tag_bank.load_tags()
    want = set(names)
    out = set()
    for qid, d in tags.items():
        if not isinstance(d, dict):
            continue
        for k, v in d.items():
            if k in want or (isinstance(v, str) and v in want):
                out.add(qid)
                break
    return out


# 本地别名规则：不依赖模型也能救回来几种最常见的换说法。
# 「中国第一」↔「中国之最」这类互转，模型偶尔抽风回空数组时全靠它兜。
_LOCAL_SWAP = [
    ('第一', '之最'), ('之最', '第一'),
    ('纪录', '之最'), ('记录', '之最'),
    ('排行', '之最'), ('排名', '之最'),
    ('唐代', '唐朝'), ('宋代', '宋朝'), ('元代', '元朝'),
    ('明代', '明朝'), ('清代', '清朝'), ('汉代', '汉朝'),
    ('唐朝', '唐代'), ('宋朝', '宋代'), ('明朝', '明代'), ('清朝', '清代'),
]


def local_aliases(name):
    """按常见换说法生成几个变体，不做模型调用。"""
    out = []
    for a, b in _LOCAL_SWAP:
        if a in name and b not in name:
            out.append(name.replace(a, b))
    return out


SCOPE_CACHE = os.path.join(HERE, '_topic_scope.json')


def _scope_cache():
    try:
        return json.load(io.open(SCOPE_CACHE, encoding='utf-8'))
    except Exception:
        return {}


def scope_filter(name, items):
    """别名额外带进来的题，逐条判是不是真的在讲主题本身。

    2026-12-03：主题映射给的别名太泛（中国航天→月球），把月亮歌曲、物理题、
    外国登月都带进来了。别名层的题必须再过一道同域校验。

    判不准 / 模型不可用一律丢掉——宁可题不够走补题链路，也不能把不相干的题
    当专题题出。结果按 (主题, 题id) 缓存，同一题不重复问。
    """
    items = list({x.get('id'): x for x in items if x.get('id')}.values())
    if not name or not items:
        return []
    cache = _scope_cache()
    by_theme = cache.setdefault(name, {})
    todo = [x for x in items if x.get('id') not in by_theme]
    if todo:
        import ai_client
        if not ai_client.ready():
            return []
        for start in range(0, len(todo), 10):
            batch = todo[start:start + 10]
            lines = '\n'.join('%s | %s' % (x.get('id'), (x.get('stem') or '')[:70])
                              for x in batch)
            prompt = (
                '用户输入的主题是「%s」。下面这些题是通过主题的别名匹配出来的，'
                '但其中一些只是碰巧用了同一个词，考的其实是别的东西。\n\n'
                '逐条判断：这道题考的知识点是不是「%s」本身？\n'
                '判据：直接考这个主题下的人、事、物、工程、成就、时间地点 → 是；'
                '只是用了主题里的某个字或词，考的是别的领域 → 否；'
                '跟主题只是同类关系（比如主题是某国航天，题目讲的是外国航天）→ 否；'
                '拿不准 → 否。\n\n'
                '只输出 JSON：{"verdict":[{"id":"题id","ok":true},'
                '{"id":"题id","ok":false}]}\n\n题目（id | 题干）：\n%s'
                % (name, name, lines))
            got = []
            try:
                txt = ai_client.chat([{'role': 'user', 'content': prompt}],
                                     temperature=0.1, max_tokens=900, timeout=90,
                                     tag='同域校验')
                m = re.search(r'\{[\s\S]*\}', txt or '')
                if m:
                    got = json.loads(m.group(0)).get('verdict') or []
            except Exception:
                got = []
            verdict = {}
            for v in got:
                try:
                    verdict[str(v.get('id'))] = bool(v.get('ok'))
                except Exception:
                    pass
            # 这一批没判出来的（含模型失败）一律记 False，免得下轮重复问
            for x in batch:
                qid = x.get('id')
                by_theme[qid] = verdict.get(str(qid), False)
        try:
            json.dump(cache, io.open(SCOPE_CACHE, 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
        except Exception:
            pass
    return [x for x in items if by_theme.get(x.get('id')) is True]


def topic_ids(name, pool=None):
    """专题对应的题 id。

    三层：
      1. 字面匹配（标签 / 题干 / topic 字段）
      2. 字面不够时问一次模型，让它把主题映射到题库现有的分类和标签上
      3. 用映射出来的词再匹配一遍，并进去

    第 2 层是 2026-12-01 加的。只靠字面时同义说法掉得太狠：
    「唐代」14 道 vs「唐朝」83 道，「古代诗人」2 道 vs「诗人」34 道。
    代价是一次模型调用，所以只在字面结果少于 TOPIC_AI_MIN 时触发，
    且结果落盘缓存，同一主题不会重复问。
    """
    ids = _literal_ids(name, pool)
    if name and len(ids) < TOPIC_AI_MIN:
        # 先用本地规则兜一遍（零成本），再问模型
        for alt in local_aliases(name):
            ids |= _literal_ids(alt, pool)
    # 问模型之前先卡一道下限：字面已经够出一期，就别扩了。
    # 「太阳系之最」字面 20 道，够两期，但 20<30 会触发下面这段，
    # 模型把它映射成「天文 / 宇宙」，宇宙题就混进来。
    if name and len(ids) < TOPIC_AI_MIN and len(ids) < max(PER_EPISODE, 10):
        subs = []
        for alt in ai_aliases(name, pool):
            sub = _literal_ids(alt, pool)
            if sub and len(sub) <= 400:
                subs.append(sub)
        subs.sort(key=len)
        extra = set()
        for sub in subs[:4]:
            extra |= (sub - ids)
        if extra and pool:
            # 别名带进来的题过同域校验：题干里只是碰巧有「月球」这种词的，
            # 跟主题不同域，别混进专题池。判据不清时一律丢。
            byid = {x.get('id'): x for x in pool}
            keep = scope_filter(name, [byid[i] for i in extra if i in byid])
            ids |= {x['id'] for x in keep}
    return ids


def topic_pool(used, jd, op, allow_pol, theme):
    """按排重集合取一次专题题池，顺手剔掉答案是主题本身的送分题。"""
    jd_all = pool_filter(jd, used, allow_pol, need_opts=False)
    op_all = pool_filter(op, used, allow_pol)
    if TAG_FILTER:
        # 限定标签：只从打了这些标签的题里抽，主题的题池（字面+模型扩词）不再参与
        ids = tag_ids(TAG_FILTER)
    else:
        ids = topic_ids(theme, op_all + jd_all)
    jd_t = [x for x in jd_all if x['id'] in ids and not answer_is_theme(x, theme)]
    op_t = [x for x in op_all if x['id'] in ids and not answer_is_theme(x, theme)]
    return jd_t, op_t


def kw_hit(x):
    """题干、解析或任一选项里出现过任一关键词。"""
    if not KW:
        return True
    hay = (x.get('stem') or '') + ' ' + (x.get('expl') or '')
    for o in (x.get('opts') or []):
        hay += ' ' + (o.get('v') if isinstance(o, dict) else str(o))
    return any(k in hay for k in KW)


def answer_is_theme(x, theme):
    """答案是主题词本身 → 专题模式下等于送分，要剔掉。

    主题是「李白」，还问「《静夜思》的作者是谁」，观众看一眼封面就知道答案了。
    朝代同理：「唐朝」专场里问「李白生活在哪个朝代」也是送分。
    """
    opts = x.get('opts') or []
    ans = (x.get('ans') or '').strip().upper()
    t = (theme or '').strip()
    if not opts or not t or ans not in ('A', 'B', 'C', 'D'):
        return False
    i = 'ABCD'.index(ans)
    if i >= len(opts):
        return False
    o = opts[i]
    v = (o.get('v') if isinstance(o, dict) else str(o)) or ''
    v = v.strip().strip('《》〈〉「」“”‘’\'" ')
    if not v:
        return False
    if v == t:
        return True
    # 「李白、杜甫」「李白《清平调》」这类都算送分；
    # 主题只有一个字时（如「唐」）别误伤「唐太宗」
    return len(t) >= 2 and t in v

# 驾考题剔除：法规会变、地方性条款多，答案容易有歧义（2026-11 决定）
EXCLUDE_SRC = {'驾考'}

POLITIC_TOPICS = {'新思想', '时事政治', '马克思主义', '毛中特', '政治理论'}
POLITIC_WORDS = ('不忘初心', '主题教育', '习近平', '十九大', '二十大', '总书记',
                 '中央经济工作会议', '政府工作报告', '三中全会', '五年规划',
                 '一带一路', '党的十八', '党的十九', '党的二十大',
                 '社会主义社会', '社会主义市场', '社会主义核心')

# 难度配比：简单 / 中等 / 困难
DIFF_MIX = [(0, 0.4), (1, 0.4), (2, 0.2)]

HARD_TOPICS = {'法律常识', '经济常识', '马克思主义', '毛中特'}


def _norm(items):
    """只压掉换行和多余空格，不删单空格——单个空格往往就是填空位。"""
    for x in items:
        x['stem'] = re.sub(r'[ \t]*\n[ \t]*', ' ', x['stem'])
        x['stem'] = re.sub(r' {2,}', ' ', x['stem']).strip()
    return items


def load():
    jd = json.load(io.open(os.path.join(HERE, 'judge-bank.json'), encoding='utf-8'))
    op = json.load(io.open(os.path.join(HERE, 'unified.json'), encoding='utf-8'))
    # 百万英雄：补过干扰项的那批也进四选一池子
    for extra in ('mh-unified.json', 'song-unified.json', 'poem-unified.json',
                  'facts-unified.json', 'classics-unified.json', 'k12-unified.json',
                  'jiaguo-unified.json', 'huizong-unified.json',
                  'rescue-unified.json', 'douyin-unified.json',
                  'libai-unified.json', 'topic-unified.json'):
        p = os.path.join(HERE, extra)
        if os.path.exists(p):
            op = op + json.load(io.open(p, encoding='utf-8'))
    jd = [x for x in jd if x.get('src') not in EXCLUDE_SRC]
    op = [x for x in op if x.get('src') not in EXCLUDE_SRC]
    # 诗词解析的覆盖层（出处 + 原句，见 poem_expl.py）。
    # 放在这里而不是改题库文件，重新生成题库也不会把改动冲掉
    fx = os.path.join(HERE, 'expl-fix.json')
    if os.path.exists(fx):
        try:
            table = json.load(io.open(fx, encoding='utf-8'))
            for x in op:
                if x['id'] in table:
                    x['expl'] = table[x['id']]
        except Exception:
            pass
    # 页面上采纳的改动（改解析 / 删坏题）优先级最高，盖在上面两层之上
    op = bank_fix.apply(op, jd)
    return _norm(jd), _norm(op)


def history():
    p = os.path.join(HERE, 'history.json')
    if os.path.exists(p):
        return json.load(io.open(p, encoding='utf-8'))
    return {'episodes': []}


def used_recently(h, days=None):
    """最近 days 天内出过的题 id。

    两条口径，都是用户 2026-12-01 明确要的：
      1. 只算真出过视频的期。历史里以「_」开头的 video 是测试片
         （我自己跑自检留下的），不该占排重名额。
      2. 按天数算，不按「第几期」。超过 AVOID_DAYS 的题会回到池子里，
         再由 OLD_RATIO 控制最多占三成。
    days 传 0 表示不排重。
    """
    if days == 0:
        return set()
    span = AVOID_DAYS if days is None else days
    cutoff = time.time() - span * 86400
    ids = set()
    for ep in h['episodes']:
        if (ep.get('video') or '').startswith('_'):
            continue                      # 测试片不算
        if (ep.get('ts') or 0) >= cutoff:
            ids.update(ep.get('ids') or [])
    return ids


def used_ever(h):
    """历史上所有真出过视频的题。用来区分「老题」和「从没出过的新题」。"""
    ids = set()
    for ep in h['episodes']:
        if (ep.get('video') or '').startswith('_'):
            continue
        ids.update(ep.get('ids') or [])
    return ids



# 数学题只留「定理/性质」这类知识，计算题和应用题在入库这一关就剔掉
MATH_KEEP = ('定理', '定律', '性质', '定义', '公理', '法则', '内角和', '公式中',
             '表示什么', '单位是', '概念', '进制')
# 铁定是算术题的标记：出现就是计算题，不用再看有没有数字
MATH_CALC = ('=', '×', '÷', 'lg', 'log', 'sin', 'cos', 'tan', '开方', '根号',
             '之和', '平均', '几倍', '概率', '排列组合', '成比例', '比例尺',
             '约等于', '算式', '换算', '还剩', '共多少', '需要多少')
# 这些词只是「像算术题」，得配上数字才算。
# 家国小百科里「我国有多少个省份」「面积大约是多少万平方千米」这类国情题
# 一旦按词表硬判就被当成算术题整批筛掉了
MATH_WEAK = ('平方', '立方', '多少元', '多少岁', '多少人', '多少个', '多少米',
             '多少千米', '多少分钟', '多少小时', '第几')



# 各来源里都出现过的明显错字
TYPO = {'破釜成舟': '破釜沉舟', '破斧沉舟': '破釜沉舟',
        '再所不辞': '在所不辞', '一如继往': '一如既往'}


def tidy_text(t):
    """清掉数据里的零散空格。

    题库里常有「1945年， 在《生命是什么》」这种多了空格的句子，
    卡片上看着像漏字，配音念到这里还会不自然地顿一下。
    填空位那类题在 stem_ok 里已经整道剔掉了，所以这里可以放心压空格。
    """
    if not t:
        return t
    t = t.replace('\u3000', ' ').replace('\xa0', ' ')
    # 中文标点前后的空格
    t = re.sub(r'\s+(?=[，。、；：？！）】》」』])', '', t)
    t = re.sub(r'(?<=[（【《「『])\s+', '', t)
    # 汉字之间的空格（含单个）
    t = re.sub(r'(?<=[\u4e00-\u9fa5])\s+(?=[\u4e00-\u9fa5])', '', t)
    t = re.sub(r'\s{2,}', ' ', t)
    for bad, good in TYPO.items():
        t = t.replace(bad, good)
    return t.strip()


def is_math_calc(stem):
    """是不是「要动笔算」的题。真·数学知识题（如三角形内角和是多少）放行。

    两道判据，命中任一即算算术题：
    1) 词表：算式符号、之和、平均、多少元……
    2) 量词组合：「数字 + 单位」且带「多少/几/共/平均/倍」——
       这条是为了抓「稿费每个字 30 元，他能收到多少」这种不带标准词的应用题。
    """
    if any(k in stem for k in MATH_KEEP):
        return False
    # 词表里有明确算术标记的（成比例、比例尺、算式、算式符号）不必看数字
    # ——「下列四组线段（单位：cm）能成比例的是」数字在选项里，题干一个都没有
    if any(k in stem for k in MATH_CALC):
        return True
    if not re.search(r'\d', stem):
        return False
    if any(k in stem for k in MATH_WEAK):
        return True
    has_qty = re.search(r'\d+\s*(元|角|米|千米|公里|厘米|毫米|岁|人|个|只|棵|件|天|'
                        r'小时|分钟|秒|斤|公斤|吨|升|毫升|度|倍|段|次|条|张|页|层|圈|'
                        r'm|km|cm|mm|kg|s|h|N|W|V|A|J)', stem)
    has_ask = any(w in stem for w in ('多少', '几', '共', '平均', '倍', '剩',
                                      '多长', '多高', '多重', '多远', '多快'))
    return bool(has_qty and has_ask)


def stem_ok(stem, allow_politic=False):
    """题干必须自洽：收尾有标点、中间没有空位、不是多选表述、不是地方题。"""
    if not stem.endswith(('。', '？', '！', '：', '?')):
        return False
    # 填空位：汉字之间夹空格、下划线、空括号
    if re.search(r'[\u4e00-\u9fa5] +[\u4e00-\u9fa5]', stem):
        return False
    if re.search(r'[（(]\s*[）)]|_|＿', stem):
        return False
    if re.search(r'[（(] +[）)]', stem):
        return False
    # 题干指着图（「下图」「图片」「表格」），但卡片上没有图，观众没法答
    if any(w in stem for w in ('下图', '上图', '如图', '图中', '表格', '图片', '下表')):
        return False
    # 带「目前/当前/近年」的统计数字，过几年就错（行测 2016 真题里特别多）
    if any(w in stem for w in ('目前我国', '当前我国', '近年来', '截至目前', '至今已')):
        return False
    # 计算题、应用题：入库就剔，别等到出片才发现观众算不过来
    if is_math_calc(stem):
        return False
    # 指代前文（「上题正确选项的人物…」），单题成卡时没有上下文，观众无从下手
    if any(w in stem for w in ('上题', '上一题', '上述', '此题', '该题', '前一题', '以上材料')):
        return False
    # 题干打头就是「这首诗/这首词」，说明原题把诗文放在了前面，单题成卡时没有那段文字
    if re.match(r'^(这|该|此)(首|篇|句|段)', stem):
        return False
    if '正确的有' in stem or '的有：' in stem or '有：' in stem:
        return False
    if not allow_politic and any(w in stem for w in POLITIC_WORDS):
        return False
    if '街' in stem:
        return False
    return True


def short_expl(x, limit=34):
    """解析定稿：优先用 AI 改写过的，没有就规则压一句。
    画面和配音都吃这一个字段，避免「看着一大段、听着半截」。"""
    ai = (x.get('expl_ai') or '').strip()
    if ai:
        return ai if ai.endswith(('。', '！', '？')) else ai + '。'
    t = (x.get('expl') or '').strip()
    if not t:
        return ''
    t = re.sub(r'^[ABCD]项(正确|错误|说法正确|说法错误|中)[，、：:]?', '', t).strip()
    t = re.sub(r'^(本题|该题|此题)[^，。]*[，。]', '', t).strip()
    # 自己生成的解析（事实表/古文/诗词/歌曲）本来就是「结论。补充。」两句，别压缩
    if x.get('src') in ('事实', '古文', '诗词', '歌曲') and len(t) <= 46:
        return t if t.endswith(('。', '！', '？')) else t + '。'
    # 本来就不长就原样用，别按句子切——切了只剩前半句，等于把说明丢了
    if len(t) <= limit:
        return t if t.endswith(('。', '！', '？')) else t + '。'
    for sent in re.split(r'(?<=[。！？])', t):
        sent = sent.strip().strip('，、；')
        if len(sent) < 8:
            continue
        if any(k in sent[:8] for k in ('本题考查', '本题主要', '本题旨在', '故本题',
                                       '因此选', '故答案', '综上')):
            continue
        if len(sent) <= limit:
            return sent if sent.endswith(('。', '！', '？')) else sent + '。'
        head = sent[:limit]
        cut = max(head.rfind('，'), head.rfind('、'), head.rfind('；'))
        out = head[:cut] if cut > 10 else head
        if out.count('「') > out.count('」'):      # 引号没闭合，补上，别让画面停在半句
            out += '」'
        return out + '。'
    first = re.split(r'[。！？]', t)[0].strip()
    return (first + '。') if first else ''


def ans_text(x):
    """这道题正确答案的文本（不是 A/B/C/D 那个字母）。"""
    o = x.get('opts') or []
    a = x.get('ans') or ''
    if a in 'ABCD' and len(o) == 4:
        return o['ABCD'.index(a)]
    return a


def dedupe_by_answer(items, rng):
    """同一期里答案相同的题只留一道。

    观众连着答两道「瓦剌」就会觉得在重复——哪怕一道问谁俘虏了皇帝、一道问谁击退了敌军。
    排序时难度低的优先留下（简单的题更该保留）；同难度里清单靠前的优先，
    免得开场那道「哪个朝代」被同答案的题随机挤掉（实测网页和命令行两次生成，
    一次有朝代题、一次没有，就是这里随机的）。
    判断题不参与：它们的答案只有「正确/错误」，按这个规则一期就只能留两道。
    """
    import dedup                  # 局部导入：dedup 会反过来读题库，别在模块级互相引
    judge = [x for x in items if x.get('t') == 'judge']
    choices = sorted([x for x in items if x.get('t') != 'judge'],
                     key=lambda x: (x.get('diff') if x.get('diff') is not None else 1,
                                    x.get('slot') or 999, -open_rank(x), rng.random()))
    seen, out = set(), []
    for x in choices:
        k = dedup.norm(ans_text(x))
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(x)
    return out + judge


# 开场的入口题：观众认识一个人物，顺序天然是「谁 → 什么身份 → 什么称号 →
# 干了什么」。同一档里如果不给这层优先级，纯随机排，「唐太宗晚年写什么书」
# 可能排在第 2 题，而「庙号是什么」掉到第 7。（用户实测反馈）
OPEN_HINT = (
    ('庙号', 3), ('谥号', 3), ('尊号', 3), ('称号', 3), ('身份', 3),
    ('朝代', 3), ('年号', 3), ('称帝', 3), ('即位', 3), ('登基', 3),
    ('建立', 2), ('开国', 2), ('本名', 2), ('原名', 2), ('关系', 2),
    ('父亲', 2), ('生母', 2), ('兄弟', 2), ('玄武门', 2), ('起兵', 2),
    ('统一', 1), ('去世', 1), ('安葬', 1), ('陵', 1),
)


def open_rank(x):
    """越像「开场该问的」分数越高。只在一档内部排序用，不跨档。"""
    s = x.get('stem') or ''
    return max([w for k, w in OPEN_HINT if k in s] or [0])


def arrange_difficulty(items, rng, easy_head=EASY_HEAD):
    """排题序：从简单到困难，一路往上；同一档内按清单编号。

    2026-11-28 用户改的口径：原来是「前几道简单，后面中难交替」，现在单调递增。
    同一档内先看 slot（二十格清单给的位次，本身就是由浅入深），
    没有 slot 的老题退回「开场度」：庙号/称号/身份在前，其余随机。
    """
    b = {0: [], 1: [], 2: []}
    for x in items:
        b[min(2, max(0, int(x.get('diff') or 0)))].append(x)
    for v in b.values():
        # 有清单编号的按编号（它就是由浅入深的顺序），其余的按开场度排。
        # open_rank 只是软偏好：李时珍没有庙号，命不中就落到 0，不会因此排不上。
        v.sort(key=lambda x: (x.get('slot') or 999, -open_rank(x), rng.random()))
    return b[0] + b[1] + b[2]


def difficulty(x):
    """0 简单 / 1 中等 / 2 困难。"""
    st = x['stem']
    opts = x.get('_opts') or []
    s = 0
    if len(st) > 26:
        s += 1
    if len(st) > 34:
        s += 1
    if opts and max(len(o) for o in opts) > 7:
        s += 1
    if any(k in st for k in ('错误', '不属于', '不正确的', '无关')):
        s += 1
    if x.get('topic') in HARD_TOPICS:
        s += 1
    if re.search(r'\d{4}\s*年|第[一二三四五六七八九十]+次|世纪', st):
        s += 1
    return 0 if s <= 1 else (1 if s <= 3 else 2)


def too_similar(a, b, k=5):
    """两句话算不算撞题。

    原来是「只要共用一个 k 字片段就算」，太狠了——历史题大量共用
    「的时间是？」「的是？」这种尾巴，于是一期 20 题被削到 10 题。
    改成看重合比例：至少要 3 个片段、且过半重合，才算同一道题换个说法。
    """
    ga = {a[i:i + k] for i in range(len(a) - k + 1)}
    gb = {b[i:i + k] for i in range(len(b) - k + 1)}
    if not ga or not gb:
        return False
    inter = len(ga & gb)
    return inter >= 3 and inter / min(len(ga), len(gb)) >= 0.5


def dedupe(items, k=5):
    out = []
    for x in items:
        if any(too_similar(x['stem'], y['stem'], k) for y in out):
            continue
        out.append(x)
    return out


def take_balanced(pool, n, rng):
    """按答案分组轮转，保证 ABCD 均匀；同答案里优先没出现过的考点。"""
    by_ans = collections.defaultdict(list)
    for x in pool:
        by_ans[x['ans']].append(x)
    for v in by_ans.values():
        rng.shuffle(v)
    order = sorted(by_ans, key=lambda a: len(by_ans[a]))
    out = []
    while len(out) < n and any(by_ans[a] for a in order):
        for a in order:
            if not by_ans[a] or len(out) >= n:
                continue
            seen = {y['topic'] for y in out}
            bucket = by_ans[a]
            idx = next((i for i, c in enumerate(bucket) if c['topic'] not in seen), 0)
            out.append(bucket.pop(idx))
    return out


def pool_filter(items, used, allow_politic, need_opts=True):
    out = []
    for x in items:
        if x['id'] in used:
            continue
        st = x['stem']
        if not (8 <= len(st) <= MAX_STEM):
            continue
        if not stem_ok(st, allow_politic):
            continue
        # 解析得说人话：没有、太短、或者只是「本题主要考查…」这类套话，这题不要
        ex = short_expl(x)
        if len(ex) < 12 or any(k in ex for k in ('本题考查', '本题主要', '本题旨在', '故本题')):
            continue
        if need_opts:
            opts = [o['v'] for o in x['opts']]
            if len(opts) != 4 or max(len(o) for o in opts) > MAX_OPT:
                continue
            x['_opts'] = opts
        else:
            x['_opts'] = []
        out.append(x)
    return out


def pick_by_difficulty(pool, n, rng):
    """按 4:4:2 的难度配比取题，取不到就往下顺延。"""
    groups = collections.defaultdict(list)
    for x in pool:
        groups[x.get('diff', difficulty(x))].append(x)
    # 同一档内先排有 slot 的（清单给的结构位次），再排没有的。
    # 不这么排的话，库里那些没有 slot 的老题会按题干长短估档，随机把
    # 「哪个朝代」这种开场题挤掉——实测诸葛亮那期连跑三次，
    # 开场全是「后人常称为什么」，朝代题一次都没进来。
    # 清单 slot 优先只给「人物 / 朝代」这种单一实体专题用。
    # 泛主题（常识、唐诗、世界之最…）的池子是杂拌，带 slot 的只是历史遗留的
    # 个别旧批次：实测「常识」池 910 道里只有 24 道带 slot，21 道是唐诗专题，
    # 无条件优先会让整期被那一批题占满（用户看到的就是「常识主题全出唐朝」）。
    # 同档内的开场顺序仍由 arrange_difficulty 按 slot 排，这里只决定抽取优先级。
    try:
        import make_topic
        _slot_first = make_topic.classify_theme(TOPIC) in ('person', 'dynasty')
    except Exception:
        _slot_first = False
    for v in groups.values():
        rng.shuffle(v)
        if _slot_first:
            v.sort(key=lambda x: 0 if x.get('slot') else 1)

    quota = [max(1, round(n * r)) for _, r in DIFF_MIX]
    while sum(quota) > n and max(quota) > 1:
        quota[quota.index(max(quota))] -= 1
    while sum(quota) < n:
        quota[-1] += 1

    out = []
    for lvl, q in zip([d for d, _ in DIFF_MIX], quota):
        out += groups[lvl][:q]
        groups[lvl] = groups[lvl][q:]
    # 配额没凑齐就从剩下的补
    rest = [x for lvl in groups for x in groups[lvl]]
    rng.shuffle(rest)
    out += rest[:max(0, n - len(out))]
    return out[:n]


def main(seed=None):
    global PER_EPISODE, CATEGORY, TOPIC_MODE
    rng = random.Random(seed)
    jd, op = load()
    if TAG_FILTER:
        TOPIC_MODE = 'pure'    # 限定标签模式不混通用题，混进来就不是那一批了
    used = used_recently(history())
    if CATEGORY in ('地理国情', '时政'):
        used = set()      # 小类目不排重，否则第二期就没题了
    # 补题时把已经出过的题排掉，避免补出来重复
    _ex = {x for x in (os.environ.get('EXCLUDE_IDS') or '').split(',') if x.strip()}
    if _ex:
        used = used | _ex

    allow_pol = (CATEGORY == '时政')
    topics = CAT_MAP.get(CATEGORY)
    # 专题模式下不分配判断题：专题题全是四选一，分了名额也抽不到，
    # 那几个名额会白丢（实测「李世民」20 道的名额只出了 13 道）
    need_judge = PER_EPISODE >= 4 and CATEGORY in ('综合', '生活常识') and not TOPIC

    jd_all = pool_filter(jd, used, allow_pol, need_opts=False)
    op_all = pool_filter(op, used, allow_pol)

    # 只填了限定标签、没填主题：池子也直接收窄到这个标签
    if TAG_FILTER and not TOPIC:
        _tids = tag_ids(TAG_FILTER)
        jd_all = [x for x in jd_all if x['id'] in _tids]
        op_all = [x for x in op_all if x['id'] in _tids]
        if len(jd_all) + len(op_all) < PER_EPISODE:
            raise SystemExit(
                '限定标签「%s」里能抽的题只有 %d 道，不够 %d 道。'
                '（标签没写错的话，就是这个标签下还没题，或者能出的已经排重掉了；'
                '限定标签留空可改用主题池。）'
                % ('、'.join(TAG_FILTER), len(jd_all) + len(op_all), PER_EPISODE))

    # 专题：题目池直接收窄到该实体，题类的筛选（历史/地理那些）不再叠加，
    # 否则「秦朝」里讲兵马俑的题（题材算文化）会被筛掉
    mix_general = []
    if TOPIC:
        # 题不够时先让服务端联网补题，这是主线规则（2026-12-02 用户明确）。
        # 原来这里无条件逐级放宽（30天→7天→不排重），只要放宽后凑得够就返回成功，
        # 服务端看到成功就不会补题，于是老题原样回流——实测世界之最一期 20 道里
        # 9 道跟上期一模一样。现在默认只走严格排重，不够就 SystemExit 触发补题；
        # 只有服务端确认补题已经尽力（ALLOW_RELAX=1）才逐级放宽。
        _relax = os.environ.get('ALLOW_RELAX') == '1'
        _levels = ((AVOID_DAYS, '正常排重（%d 天内）' % AVOID_DAYS),
                   (7, '放宽到只排 7 天'),
                   (0, '不排重')) if _relax else (
                   (AVOID_DAYS, '正常排重（%d 天内）' % AVOID_DAYS),)
        h_now = history()
        best = None
        for n_avoid, label in _levels:
            u = used_recently(h_now, n_avoid)
            # 补题时传进来的 EXCLUDE_IDS 每一轮都要并上。
            # 原来只并进了 used，而专题模式走的是这一行的 u，_ex 整个丢了——
            # 实测排除 8 道去补 6 道，补回来的 6 道里 3 道就是刚排除的那几道，
            # 用户看到的就是「补的全跟前面重合」。
            u = u | _ex
            jd_t, op_t = topic_pool(u, jd, op, allow_pol, TOPIC)
            if KW:
                # 只筛不抛：这一轮排重太狠时后面还会放宽，抛了就没机会了。
                # 全轮次都没有，循环结束后按「池子为 0」统一处理。
                jd_t = [x for x in jd_t if kw_hit(x)]
                op_t = [x for x in op_t if kw_hit(x)]
            if BAND_SET:
                jd_f = [x for x in jd_t if x.get('diff') in BAND_SET]
                op_f = [x for x in op_t if x.get('diff') in BAND_SET]
                # 指定档够用就只用它们；不够就退回全池——总比一道都补不出来强
                if len(jd_f) + len(op_f) >= PER_EPISODE:
                    jd_t, op_t = jd_f, op_f
                else:
                    print('指定的难度档只有 %d 道（要 %d 道），退回全池'
                          % (len(jd_f) + len(op_f), PER_EPISODE))
            n = len(jd_t) + len(op_t)
            if best is None or n > best[0]:
                best = (n, jd_t, op_t, label)
            if n >= PER_EPISODE:
                best = (n, jd_t, op_t, label)
                break
        n_topic, jd_all, op_all, used_label = best
        # label 实际是「正常排重（30 天内）」，跟裸串「正常排重」永远不相等，
        # 于是正常排重也打印「题池不够…可能有重复」，把人吓一跳。
        # 只有真的走到放宽档才提示。
        if not used_label.startswith('正常排重'):
            print('题池不够，%s（可用 %d 道，本期可能有重复）' % (used_label, n_topic))
        # 补题时只要一两道，按「够不够这一两题」判断，不能拿一期的 8 道门槛卡它。
        # 卡了就会走 SystemExit → 服务端以为题库没题 → 白跑一轮两分钟的补题。
        # 关键词补题只要两三道，同样不该拿一期的门槛卡它
        _min = min(TOPIC_MIN, PER_EPISODE) if (BAND_SET or KW) else TOPIC_MIN
        # 严格排重模式下不允许「有多少出多少」：差一道也要报错，让服务端去补题。
        # 否则 19/20 会被当成成功返回，补题链路永远不触发。
        if not _relax and not (BAND_SET or KW) and n_topic < PER_EPISODE:
            _min = PER_EPISODE
        if n_topic < _min:
            if TAG_FILTER:
                raise SystemExit(
                    '限定标签「%s」里能抽的题只有 %d 道，不够 %d 道。'
                    '（这个标签下的题还没出过/已经排重掉了；把限定标签留空可改用'
                    '「%s」主题池，或者先往这个标签下补题。）'
                    % ('、'.join(TAG_FILTER), n_topic, _min, TOPIC))
            raise SystemExit(
                '「%s」全库只有 %d 道能出（已扣掉答案是「%s」本身的送分题），'
                '不够 %d 道。要么补题，要么换个主题。'
                % (TOPIC, n_topic, TOPIC, _min))
        if TOPIC_MODE == 'mix':
            mix_general = [x for x in pool_filter(op, used, allow_pol) if x['id'] not in ids]
        elif n_topic < PER_EPISODE:
            PER_EPISODE = n_topic          # 纯专题：有多少出多少，别硬凑
        CATEGORY = '综合'                  # 专题模式不走题类筛选
        topics = None

    if CATEGORY == '综合':
        op_jk = []      # 驾考已剔除
        op_xc = [x for x in op_all if x['topic'] not in POLITIC_TOPICS]
    else:
        op_jk = [x for x in op_all if x['topic'] in topics and x['topic'] == '科目一']
        op_xc = [x for x in op_all if x['topic'] in topics and x['topic'] != '科目一']
        src_only = SRC_ONLY.get(CATEGORY)
        if src_only:
            op_xc = [x for x in op_xc if x.get('src') in src_only]

    # 去掉驾考后判断题源几乎清零（只剩中学历史，且大多没有解析），池子空就别硬凑
    n_judge = round(PER_EPISODE * JUDGE_RATIO) if (need_judge and jd_all) else 0
    n_opt = PER_EPISODE - n_judge

    # 专题题池先标一遍难度。池子里的题大多没有 diff 字段，不标的话
    # pick_by_difficulty 只能按「题干长度」猜——短题干一律算简单，
    # 实测「唐太宗晚年撰写哪部书」被判成简单排到第 2 题，
    # 而「李世民的庙号是什么」被判成中等。这是用户看到「第一题就很难」的原因。
    if TOPIC and not BAND_SET:
        try:
            import level
            level.apply(op_all, only_missing=True)
            if jd_all:
                level.apply(jd_all, only_missing=True)
        except Exception:
            pass

    picked = []
    if n_judge:
        js = dedupe(take_balanced(jd_all, n_judge * 4, rng), k=10)[:n_judge]
        picked += [(x, 'judge') for x in js]
    pool_opt = op_jk + op_xc if CATEGORY in ('综合', '生活常识') else op_xc
    if BAND_SET:
        # 指定了档位就只从这一档拿，别再按 4:4:2 去别的档配
        _p = list(pool_opt)
        rng.shuffle(_p)
        picked += [(x, 'opt') for x in _p[:n_opt]]
    else:
        # 老题配额（用户 2026-12-01 要的）：超过 AVOID_DAYS 天没出过的题可以回来，
        # 但一期最多占三成。所以先用「没出过的新题」抽，不够了才拿老题补，
        # 且补的量不超过 n_opt * OLD_RATIO。
        _h = history()
        _old_ids = used_ever(_h) - used_recently(_h, AVOID_DAYS)
        _fresh = [x for x in pool_opt if x['id'] not in _old_ids]
        _older = [x for x in pool_opt if x['id'] in _old_ids]
        _cap = max(0, int(round(n_opt * OLD_RATIO)))
        _got = pick_by_difficulty(_fresh, n_opt, rng)
        if len(_got) < n_opt and _older and _cap > 0:
            _need = min(n_opt - len(_got), _cap)
            _add = pick_by_difficulty(_older, _need, rng)
            if _add:
                print('  老题回补 %d 道（30 天前提过，上限 %d 道）' % (len(_add), _cap))
            _got += _add
        picked += [(x, 'opt') for x in _got]
    if os.environ.get('PICK_DEBUG'):
        print('[dbg] 池=%d(判断%d/选择%d) 目标=%d 判题名额=%d 选中=%d'
              % (len(op_all) + len(jd_all), len(jd_all), len(op_all),
                 PER_EPISODE, n_judge, len(picked)))

    if len(picked) < PER_EPISODE:
        short = PER_EPISODE - len(picked)
        spare = [x for x in (jd_all if n_judge else []) + op_all
                 if x not in [p[0] for p in picked]
                 and (not BAND_SET or x.get('diff') in BAND_SET)]
        spare = dedupe(spare, k=6)[:short]
        picked += [(x, 'judge' if x.get('_is_judge') else 'opt') for x in spare]

    # 统一成渲染用的结构
    items = []
    for x, kind in picked:
        if kind == 'judge' or x.get('src') == '驾考' and 'opts' not in x:
            items.append(dict(id=x['id'], t='judge', topic='判断题', stem=x['stem'],
                              opts=['正确', '错误'], ans=x['ans'], expl=short_expl(x),
                              diff=x.get('diff', difficulty(x)), group=x.get('group') or ''))
        else:
            items.append(dict(id=x['id'], t='opt', topic=x['topic'] or '常识', stem=x['stem'],
                              opts=x['_opts'], ans=x['ans'], expl=short_expl(x),
                              diff=x.get('diff', difficulty(x)), group=x.get('group') or ''))

    # 同页内去撞题，删掉的从池子里补回来
    final, stems = [], []
    for it in items:
        if it['stem'] in stems:        # 题干一模一样的一定是同一道
            continue
        # 歌曲/事实类题共用同一个句式（「《X》的原唱是谁」），按字面判重会把它们全删掉，
        # 它们的差别在歌名，不在句式，所以跳过字面判重
        if it['topic'] not in ('音乐', '诗词', '神话', '常识') and any(too_similar(it['stem'], s, 5) for s in stems):
            continue
        final.append(it)
        stems.append(it['stem'])

    if len(final) < PER_EPISODE:
        used_ids = {x['id'] for x in final}
        # 先补本期池子；只有「综合」才允许跨类补，否则「地理」里会冒出诗词题
        spare = [x for x in pool_opt if x['id'] not in used_ids]
        if CATEGORY == '综合':
            spare += [x for x in op_all if x['id'] not in used_ids
                      and (not BAND_SET or x.get('diff') in BAND_SET)]
        for x in dedupe(take_balanced(spare, (PER_EPISODE - len(final)) * 4, rng), 5):
            if len(final) >= PER_EPISODE:
                break
            if any(too_similar(x['stem'], s, 5) for s in stems):
                continue
            final.append(dict(id=x['id'], t='opt', topic=x['topic'] or '常识', stem=x['stem'],
                              opts=[o['v'] for o in x['opts']], ans=x['ans'],
                              expl=short_expl(x), diff=x.get('diff', difficulty(x)), group=x.get('group') or ''))
            stems.append(x['stem'])

    # 混排：专题题不够 20 道时，用通用题补，但最多占四成
    if TOPIC and TOPIC_MODE == 'mix' and mix_general and len(final) < PER_EPISODE:
        cap = int(PER_EPISODE * TOPIC_MIX_CAP)
        used_ids = {x['id'] for x in final}
        added = 0
        cand = [x for x in mix_general if x['id'] not in used_ids]
        for x in dedupe(take_balanced(cand, (PER_EPISODE - len(final)) * 4, rng), 5):
            if len(final) >= PER_EPISODE or added >= cap:
                break
            if any(too_similar(x['stem'], s, 5) for s in stems):
                continue
            final.append(dict(id=x['id'], t='opt', topic=x['topic'] or '常识', stem=x['stem'],
                              opts=[o['v'] for o in x['opts']], ans=x['ans'],
                              expl=short_expl(x), diff=x.get('diff', difficulty(x)),
                              group=x.get('group') or ''))
            stems.append(x['stem'])
            added += 1
    items = final
    # 上面「统一成渲染用的结构」是把字典重造了一遍，只罗列了固定几个字段，
    # slot 没列进去，于是 arrange_difficulty 里按清单位次排序读到全是 None，
    # 等于清单没生效（张仲景那期实测 slot 全丢，题目还是乱的）。
    # 这里按 id 从池子里补回来，比在五处构造点逐个加字段稳。
    _sl = {}
    for _x in op_all + jd_all:
        if _x.get('slot'):
            _sl[_x['id']] = _x['slot']
    for _it in items:
        if _it['id'] in _sl:
            _it['slot'] = _sl[_it['id']]
    if os.environ.get('PICK_DEBUG'):
        print('[dbg] 去撞题后=%d' % len(items))
        print('[dbg] 带 slot 的=%d，slot 值=%s'
              % (sum(1 for x in items if x.get('slot')),
                 sorted([x.get('slot') for x in items if x.get('slot')])))


    # 同一期里答案相同的题只留一道
    _n0 = len(items)
    import dedup                  # 局部导入，和 dedupe_by_answer 里同一个理由
    _before = list(items)
    items = dedupe_by_answer(items, rng)
    if len(items) < _n0:
        _after = {y['id'] for y in items}
        print('答案去重砍掉：%s'
              % ' | '.join(y['stem'][:20] for y in _before if y['id'] not in _after))
        print('答案去重：%d → %d 道（同期答案相同的只留一道）' % (_n0, len(items)))
        # 删掉的从池子里补回来。不补的话 20 道的期每回都少一道——
        # 观众看到的是「这期只有 19 题」，没人知道是被去重吃掉的。
        _lack = PER_EPISODE - len(items)
        if _lack > 0 and not BAND_SET and not KW:
            _used = {y['id'] for y in items}
            # 池里的题 opts 是 [{'k','v'}]，ans_text 会直接返回那个字典，
            # 再丢给 dedup.norm 就 AttributeError。统一取文本。
            def _atext(q):
                o = q.get('_opts') or q.get('opts') or []
                a = q.get('ans') or ''
                if a in 'ABCD' and len(o) >= 4:
                    return o['ABCD'.index(a)]
                return a
            _seen_ans = {dedup.norm(_atext(y)) for y in items}
            _cand = dedupe([x for x in op_all + jd_all if x['id'] not in _used], k=6)
            _add = []
            for x in _cand:
                if len(_add) >= _lack:
                    break
                if dedup.norm(_atext(x)) in _seen_ans:
                    continue
                if any(too_similar(x['stem'], y['stem'], 5) for y in items + _add):
                    continue
                _add.append(dict(
                    id=x['id'], t='judge' if x.get('_is_judge') else 'opt',
                    topic=x.get('topic') or '常识', stem=x['stem'],
                    opts=['正确', '错误'] if x.get('_is_judge') else x['_opts'],
                    ans=x['ans'], expl=short_expl(x),
                    diff=x.get('diff', difficulty(x)),
                    group=x.get('group') or '', slot=x.get('slot')))
            if _add:
                print('答案去重后补回 %d 道' % len(_add))
                items = items + _add

    # 考点去重：字面判重拦不住「同一件事换个问法」。库里存量的老题
    # （百万英雄、合集那批）从来没被语义层检查过，同一期抽到两道同考点题
    # 就是这么来的——实测诸葛亮那期「草船借箭向谁借的箭」和
    # 「利用大雾智取箭矢的典故」同时出现，其实是同一件事。
    # 只在专题模式下开：通用期题材杂，一次调用换来的收益不值那几秒。
    if TOPIC and len(items) >= 4 and not os.environ.get('PICK_NO_SEMDEDUP'):
        try:
            import point_dedup
            # 补题时，被排除的那几道就是「这一期已经选好的」，
            # 必须当成 A 组让模型比一遍。只排 id 不够——同一件事换个问法
            # （「草船借箭向谁借的箭」×「大雾智取箭矢的典故叫」）id 不同、字面也不同，
            # 只有语义层拦得住，用户看到的就是「补的全跟前面重合」。
            _sel, _seen_st = [], set()
            if _ex:
                for _x in op + jd:
                    if _x.get('id') in _ex and _x.get('stem') not in _seen_st:
                        _seen_st.add(_x.get('stem'))
                        _sel.append({'stem': _x.get('stem'), 'ans': _x.get('ans'),
                                     'opts': _x.get('opts') or _x.get('_opts')})
            _idx = point_dedup.prune(items, _sel)
            if _idx:
                for i in sorted(_idx):
                    print('考点去重：X %s' % items[i - 1]['stem'][:40])
                _kept = [x for i, x in enumerate(items, 1) if i not in _idx]
                # 删掉的要用池子里剩下的题补回来，不然每次去重都少一道，
                # 二十道的期变成十九道。
                _lack = PER_EPISODE - len(_kept)
                if _lack > 0:
                    _used = {y['id'] for y in _kept}
                    _gone = {items[i - 1]['id'] for i in _idx}
                    def _atext(q):
                        o = q.get('_opts') or q.get('opts') or []
                        a = q.get('ans') or ''
                        if a in 'ABCD' and len(o) >= 4:
                            return o['ABCD'.index(a)]
                        return a
                    # 补位守两条：不把刚被删掉的那道再捞回来，也不挑同答案的
                    # （同答案的挑进来也白搭：池里剩的老题答案多半是「8月15日」那种，
                    #   再判一遍还是删，10 道变 9 道）。
                    _seen_ans = {dedup.norm(_atext(y)) for y in _kept}
                    _spare = [x for x in op_all + jd_all
                              if x['id'] not in _used and x['id'] not in _gone
                              and dedup.norm(_atext(x)) not in _seen_ans]
                    _spare = dedupe(_spare, k=6)
                    if os.environ.get('PICK_DEBUG'):
                        print('[dbg] 考点补位 lack=%d spare=%s' % (
                            _lack, [x['stem'][:16] for x in _spare]))
                    _cand = []
                    for x in _spare:
                        if any(too_similar(x['stem'], y['stem'], 5)
                               for y in _kept + _cand):
                            continue
                        _cand.append(dict(
                            id=x['id'], t='judge' if x.get('_is_judge') else 'opt',
                            topic=x.get('topic') or '常识', stem=x['stem'],
                            opts=['正确', '错误'] if x.get('_is_judge') else x['_opts'],
                            ans=x['ans'], expl=short_expl(x),
                            diff=x.get('diff', difficulty(x)),
                            group=x.get('group') or '', slot=x.get('slot')))
                    # 补回来的也要过一遍考点去重，不然刚删掉的那道又被补回去了
                    # （实测「大雾智取箭矢」删掉后，补位又把「草船借箭」旁边
                    #  那道同考点题捞了回来）。一批被判删了就拿下一批接着补，
                    # 直到够数或候选挑完。
                    _add = []
                    while _cand and len(_add) < _lack:
                        _take = _cand[:max(1, _lack - len(_add))]
                        _cand = _cand[len(_take):]
                        try:
                            _bad = point_dedup.prune(_take, _kept + _add)
                        except Exception:
                            _bad = []
                        if os.environ.get('PICK_DEBUG'):
                            print('[dbg] 考点补位 判=%s 删=%s' % (
                                [x['stem'][:14] for x in _take], sorted(_bad or ())))
                        _add += [x for i, x in enumerate(_take, 1) if i not in _bad]
                    if _add:
                        print('考点去重后补回 %d 道' % len(_add))
                        _kept = _kept + _add
                items = _kept
        except Exception as e:
            print('考点去重跳过（%s）' % str(e)[:50])

    # 补题只要一两道，这个「凑不出一期」的门槛不能套在它身上
    _floor = 1 if (BAND_SET or KW) else 3
    if len(items) < _floor:
        raise SystemExit('只剩 %d 题，凑不出一期' % len(items))

    # 判断题均匀撒进四选一
    js = [x for x in items if x['t'] == 'judge']
    os_ = [x for x in items if x['t'] == 'opt']
    rng.shuffle(js)
    rng.shuffle(os_)
    total, nj = len(items), len(js)
    slots = sorted({min(round(i * total / nj + 0.5), total - 1) for i in range(nj)}) if nj else []
    merged, oi = [], 0
    for pos in range(total):
        if slots and pos == slots[0] and js:
            merged.append(js.pop())
            slots.pop(0)
        else:
            merged.append(os_[oi] if oi < len(os_) else js.pop())
            oi += 1
    merged += js + os_[oi:]
    items = merged[:total]

    # ── 句式 / 题材配额 ──
    # 歌曲题一多，就会出现连着四条「《X》的原唱是谁」。限制同一句式最多 4 条、同一题材最多 6 条。
    def tpl(it):
        st = it['stem']
        for k, pat in (('song_orig', '歌曲《'), ('song_by', '以下哪首歌是'),
                       ('poem_next', '的下一句是'), ('poem_author', '的作者是谁'),
                       ('poem_dyn', '以下哪一句'), ('myth', '神话人物'), ('myth_rev', '主要事迹')):
            if k in ('song_orig', 'song_by') and st.startswith(pat):
                return k
            if k not in ('song_orig', 'song_by') and pat in st:
                return k
        return '其他'

    cap_tpl = max(3, round(total * 0.2))
    # 题材上限是给「综合」用的：综合一期不该出现 8 道诗词。
    # 但点明题类的分类（历史、诗词、音乐）本来就只有一个题材，
    # 30% 的上限会把 20 题砍成 6 题，等于没得选
    # 专题期整期本来就围着一个题材（都是「历史」或「人物」），再按 30% 设上限
    # 就会把 19 道砍到 10 道——用户看到的就是「明明有题却出不满」
    # 限定标签的题 topic 字段常常都是同一个（如「常识」），不能再按 30% 题材上限砍
    narrow = CATEGORY != '综合' or bool(TOPIC) or bool(TAG_FILTER)
    if narrow:
        # 点明题类时，按这个类有几个题材分：单题材（历史）不设限，
        # 多题材（诗词／古文、家国小百科）给每个题材留出够用的额度
        cap_topic = max(6, round(total / max(1, len(topics or [])) * 1.6))
    else:
        cap_topic = max(4, round(total * 0.3))
    # 音乐题句式最单一，在综合里单独压一档
    topic_cap = {} if narrow else {'音乐': max(3, round(total * 0.2))}
    # 同一期音频里往往围着一个话题问十几道（南京大屠杀那期就有 39 道），
    # 一期里同一个来源最多留 3 道，不然整期都在讲同一件事
    cap_group = max(2, round(total * 0.15))
    seen_t, seen_p = collections.Counter(), collections.Counter()
    kept, dropped = [], []
    for it in items:
        k, tp = tpl(it), it['topic']
        over_tpl = k != '其他' and seen_t[k] >= cap_tpl
        gp = it.get('group') or ''
        over_g = bool(gp) and sum(1 for y in kept if (y.get('group') or '') == gp) >= cap_group
        if over_tpl or over_g or seen_p[tp] >= topic_cap.get(tp, cap_topic):
            dropped.append(it)
            continue
        seen_t[k] += 1
        seen_p[tp] += 1
        kept.append(it)

    if dropped and len(kept) < total:
        used_ids = {x['id'] for x in kept} | {x['id'] for x in dropped}
        spare = [x for x in pool_opt if x['id'] not in used_ids]
        for x in dedupe(take_balanced(spare, (total - len(kept)) * 4, rng), 5):
            if len(kept) >= total:
                break
            k, tp = tpl(dict(stem=x['stem'], topic=x['topic'])), x['topic']
            gp = x.get('group') or ''
            over = k != '其他' and seen_t[k] >= cap_tpl
            if over or (gp and sum(1 for y in kept if (y.get('group') or '') == gp) >= cap_group) or seen_p[tp] >= topic_cap.get(tp, cap_topic):
                continue
            kept.append(dict(id=x['id'], t='opt', topic=x['topic'] or '常识', stem=x['stem'],
                             opts=[o['v'] for o in x['opts']], ans=x['ans'],
                             expl=short_expl(x), diff=x.get('diff', difficulty(x)), group=x.get('group') or ''))
            seen_t[k] += 1
            seen_p[tp] += 1
    # 凑不满时逐级放宽配额，别把被跳过的题原样塞回去（那样配额等于没设）
    for extra in range(1, 5):
        if len(kept) >= total:
            break
        for it in dropped:
            if len(kept) >= total:
                break
            if it in kept:
                continue
            k, tp = tpl(it), it['topic']
            # 放宽只放宽句式，"音乐"这种单独压过的题材不跟着放宽
            lim_p = topic_cap[tp] if tp in topic_cap else cap_topic + extra
            gp = it.get('group') or ''
            over = k != '其他' and seen_t[k] >= cap_tpl + extra
            if over or (gp and sum(1 for y in kept if (y.get('group') or '') == gp) >= cap_group) or seen_p[tp] >= lim_p:
                continue
            kept.append(it)
            seen_t[k] += 1
            seen_p[tp] += 1

    # 最后再按题干去一次重（补位有可能把重复句式带回来）
    uniq, stems2 = [], set()
    for it in kept:
        if it['stem'] in stems2:
            continue
        stems2.add(it['stem'])
        uniq.append(it)
    items = uniq[:total]
    if len(items) < total:
        have = {it['stem'] for it in items} | {it['id'] for it in items}
        fill_pool = pool_opt if CATEGORY != '综合' else (pool_opt + op_all)
        for x in dedupe(take_balanced(fill_pool, total * 3, rng), 5):
            if len(items) >= total:
                break
            if x['id'] in have or x['stem'] in have:
                continue
            # 补位也要守配额，否则音乐题会在这里悄悄超标
            k, tp = tpl(dict(stem=x['stem'], topic=x['topic'])), x['topic']
            gp = x.get('group') or ''
            over = k != '其他' and seen_t[k] >= cap_tpl
            if over or (gp and sum(1 for y in kept if (y.get('group') or '') == gp) >= cap_group) or seen_p[tp] >= topic_cap.get(tp, cap_topic):
                continue
            items.append(dict(id=x['id'], t='opt', topic=x['topic'] or '常识', stem=x['stem'],
                              opts=[o['v'] for o in x['opts']], ans=x['ans'],
                              expl=short_expl(x), diff=x.get('diff', difficulty(x)), group=x.get('group') or ''))
            seen_t[k] += 1
            seen_p[tp] += 1
            have.add(x['id'])
            have.add(x['stem'])

    # ── 题序：从简单到困难，一路往上（2026-11-28 改的口径） ──
    # 先用模型把这一期每道题的难度标一遍（有缓存，同题只问一次），
    # 字面启发式只会按长度猜，20 道里 18 道都判成简单，排出来的顺序等于没排。
    # 补题指定了档位时不要重标：这一批的任务就是「补一道简单题」，
    # 模型把它改判成中等，这一趟就白补了（实测 BANDS=easy 出来的却是 0/0/1）。
    if not BAND_SET:
        try:
            import level
            # 只补缺失档位，别重标已有档位——重标会把简单题抬成困难，
            # 一期 20 道里能多出四五道困难，曲线就变成「后半段全是难」
            level.apply(items, only_missing=True)
        except Exception:
            pass
    # 排序之前再补一次 slot。前面有六处 dict(...) 重造题目字典（去撞题补位、
    # 句式配额补位…），每处都只罗列固定几个字段，slot 全掉了。之前只在
    # 「去撞题后」补过一次，后面的配额补位又把 slot 洗没了，
    # 于是「哪个朝代」明明抽进来了，却排不到第一、最后被答案去重挤掉。
    _sl2 = {}
    for _x in op_all + jd_all:
        if _x.get('slot'):
            _sl2.setdefault(_x['id'], _x['slot'])
    for _it in items:
        if not _it.get('slot') and _it['id'] in _sl2:
            _it['slot'] = _sl2[_it['id']]
    items = arrange_difficulty(items, rng)

    # ── 答案位置均衡 ──
    # 各来源的答案位是各自随机的，合起来常出现「一屏一半是 D」。
    # 这里按 ABCD 轮流指派正确选项的位置，其余选项顺序随机，视觉上看不出规律。
    letters = 'ABCD'
    slots = [letters[i % 4] for i in range(len(items))]
    rng.shuffle(slots)
    for it, target in zip(items, slots):
        cur = list(it['opts'])
        ans_val = cur[letters.index(it['ans'])]
        cur.pop(letters.index(it['ans']))       # 按位置删，别用值比较（可能有两个一样的值）
        rng.shuffle(cur)
        pos = letters.index(target)
        it['opts'] = cur[:pos] + [ans_val] + cur[pos:]
        it['ans'] = target

    for x in items:
        x['stem'] = tidy_text(x['stem'])
        x['expl'] = tidy_text(x.get('expl') or '')
        x['opts'] = [tidy_text(o) for o in x['opts']]

    for i, x in enumerate(items, 1):
        x['no'] = '%02d' % i

    json.dump(items, io.open(os.path.join(HERE, 'episode.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    # 只是「出样题看看」不该算用掉——没生成视频的题要放回池子。
    # 所以 /preview 会带 NO_HISTORY=1 跳过这里，由真正开始出片那一步记。
    if os.environ.get('NO_HISTORY') != '1':
        h = history()
        h['episodes'].append(dict(ids=[x['id'] for x in items], topic=TOPIC))
        h['episodes'] = h['episodes'][-20:]
        json.dump(h, io.open(os.path.join(HERE, 'history.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)

    diff_cn = {0: '简单', 1: '中等', 2: '困难', 3: '太冷'}
    print('本期 %d 题【%s】难度 %s'
          % (len(items), ('%s专场' % TOPIC) if TOPIC else CATEGORY,
             collections.Counter(diff_cn.get(x['diff'], '中等') for x in items)))
    print('题序难度：', ''.join(str(x['diff']) for x in items))
    print('形态：', ''.join('J' if x['t'] == 'judge' else 'O' for x in items))
    print('答案：', dict(collections.Counter(x['ans'] for x in items)))
    return items


if __name__ == '__main__':
    main()
