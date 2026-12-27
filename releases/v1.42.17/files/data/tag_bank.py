# -*- coding: utf-8 -*-
"""给题库打实体标签，专题选题全靠这个。

结果写在 bank-tags.json：
    {"k12-cns_104_q1": {"秦朝": "朝代", "秦始皇": "人物"}}

为什么不改题库本体：题库是脚本产物，重跑 merge 会冲掉；这里做覆盖层，
和 bank-fix.json、expl-fix.json 一个路数。

两步走：
1. 规则词表先扫一遍（免费、命中就准），主要覆盖朝代、国家、人体、天文这些好认的；
2. 剩下的交给模型批量补（关思考，一道题就是几个字的输出，很便宜）。

只标「这道题在讲什么」，标不上就空着——宁可漏，不要给不相干的题硬贴标签，
专题里混进杂题比题少更难看。
"""
import io
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
TAGS = os.path.join(HERE, 'bank-tags.json')

FACETS = ('朝代', '国家', '人体', '天文', '生物', '文物', '人物', '战争',
          '文学', '艺术', '科技', '地理', '民俗')

BANKS = ('judge-bank.json', 'unified.json', 'mh-unified.json', 'k12-unified.json',
         'facts-unified.json', 'classics-unified.json', 'poem-unified.json',
         'song-unified.json', 'jiaguo-unified.json', 'huizong-unified.json',
         'rescue-unified.json')

# 规则词表：(正则, 实体, 族)。只认「明确指向」的写法，
# 「汉」不能单独出现——武汉、汉字、汉族都会误伤。
RULES = [
    # 朝代／时期
    (r'秦始皇|嬴政|兵马俑|秦长城|秦统一|焚书坑儒|大泽乡', '秦朝', '朝代'),
    (r'汉武帝|刘邦|张骞|丝绸之路|西汉|东汉|光武中兴', '汉朝', '朝代'),
    (r'唐太宗|李世民|贞观之治|开元盛世|安史之乱|唐三彩|武则天|玄奘|文成公主|藩镇', '唐朝', '朝代'),
    (r'北宋|南宋|赵匡胤|澶渊之盟|王安石变法|岳飞|宋太祖', '宋朝', '朝代'),
    (r'元朝|元代|成吉思汗|忽必烈|元朝行省', '元朝', '朝代'),
    (r'明朝|明代|朱元璋|永乐|郑和|明长城', '明朝', '朝代'),
    (r'清朝|清代|康熙|乾隆|雍正|鸦片战争|甲午战争|慈禧', '清朝', '朝代'),
    (r'三国|曹操|刘备|孙权|诸葛亮|赤壁|曹魏|蜀汉|关羽|张飞|赵云|周瑜', '三国', '朝代'),
    (r'春秋|战国|诸子百家|孔子|老子|孟子|庄子|韩非', '先秦', '朝代'),
    # 国家
    (r'美国|华盛顿|林肯|纽约|美元|白宫|硅谷', '美国', '国家'),
    (r'日本|东京|富士山|樱花|日元|明治维新', '日本', '国家'),
    (r'俄罗斯|俄国|莫斯科|西伯利亚|伏尔加', '俄罗斯', '国家'),
    (r'英国|伦敦|大本钟|英镑|莎士比亚|工业革命', '英国', '国家'),
    (r'法国|巴黎|埃菲尔|卢浮宫|拿破仑', '法国', '国家'),
    (r'德国|柏林|慕尼黑|贝多芬', '德国', '国家'),
    (r'印度|新德里|泰姬陵|恒河', '印度', '国家'),
    (r'埃及|金字塔|尼罗河|法老', '埃及', '国家'),
    (r'希腊|雅典|奥林匹斯|苏格拉底|柏拉图', '希腊', '国家'),
    # 人体：只认明确讲人体的，细胞那类归生物
    (r'人体|心脏|肝脏|肾脏|骨骼|血管|血液|大脑|神经|消化系统|呼吸系统|免疫', '人体', '人体'),
    # 天文：拆细一点，专题才有得选
    (r'太阳(?!系)', '太阳', '天文'),
    (r'地球', '地球', '天文'),
    (r'月球|月亮', '月球', '天文'),
    (r'太阳系|行星|恒星|银河|宇宙|黑洞|彗星', '宇宙', '天文'),
    # 生物
    (r'老虎|东北虎|华南虎|剑齿虎', '老虎', '生物'),
    (r'狮子', '狮子', '生物'),
    (r'大熊猫|熊猫', '大熊猫', '生物'),
    (r'恐龙|化石', '恐龙', '生物'),
    (r'植物|光合作用|树木|树叶|年轮|种子|根茎叶', '植物', '生物'),
    (r'细胞|DNA|基因|染色体', '细胞', '生物'),
    (r'大象|鲸鱼|鲨鱼|企鹅|海豚', '动物', '生物'),
    # 文物／地理
    (r'长城|故宫|兵马俑|敦煌|莫高窟|颐和园|布达拉宫', '名胜古迹', '文物'),
    (r'黄河|长江|珠峰|喜马拉雅|大运河', '山川河流', '地理'),
]

RULE_RE = [(re.compile(a), b, c) for a, b, c in RULES]

SYS = '''你是题库的标签编辑。给一批中文常识题打「这道题在讲什么」的实体标签。

对每道题输出一个对象：{"i": 序号, "e": {"实体名": "族"}}

族的取值只能是：%s

规则：
0 **朝代标签看的是「这道题考的知识属于哪个朝代」，不是题干里有没有出现朝代名。**
   - 考的是这个朝代的历史事件、制度、人物事迹、都城、文物、对外交往 → 标这个朝代，
     哪怕题干一个字都没提朝代名。要敢推断。
     例：「贞观之治出现在谁统治时期」→ 唐朝（朝代）＋唐太宗（人物）
     例：「科举制正式创立于哪个朝代」→ 隋朝（朝代）
     例：「统一六国的是谁」→ 秦朝（朝代）＋秦始皇（人物）
     例：「文成公主远嫁吐蕃」→ 唐朝（朝代）＋文成公主（人物）
   - 单纯考诗句背诵、作者归属、上下句、诗意 → **不标朝代**，只标作者和作品。
     例：「「静夜思」的作者是谁」→ 李白（人物），不标唐朝
     例：「「大漠孤烟直」的下一句」→ 王维（人物）
1 只标题目真正在讲的主体。顺带提一句的不算；问「下列哪个是水果」而选项里有苹果，不要标苹果。
2 实体名用通用叫法：秦朝（不是秦代）、美国、唐朝、大熊猫、长江。
3 一道题最多 3 个标签，标不出就 {"i": 1, "e": {}}，不要硬凑。
4 人物只在题目确实在问这个人物的事迹/作品时才标，选项里出现的人名不算。
5 只输出 JSON 数组，不要解释。

[{"i":1,"e":{"唐朝":"朝代","李白":"人物"}}]''' % '/'.join(FACETS)


def banks():
    out = []
    for f in BANKS:
        p = os.path.join(HERE, f)
        if os.path.exists(p):
            out += json.load(io.open(p, encoding='utf-8'))
    return out


def load_tags():
    if os.path.exists(TAGS):
        try:
            return json.load(io.open(TAGS, encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_tags(t):
    _write_tags(t)


def rule_tag(text):
    hit = {}
    for rx, ent, facet in RULE_RE:
        if rx.search(text):
            hit[ent] = facet
    return hit


HIST_WORDS = ('之乱', '之治', '变法', '起义', '皇帝', '在位', '制度', '统一',
              '迁都', '灭亡', '建立', '定都', '盛世', '改革', '战争')
LIT_ONLY = ('的作者', '下一句', '上一句', '出自', '全诗', '诗句', '诗中的', '描写')


def sanitize(tags, items):
    """兜底：诗词古文题上的朝代标签一律摘掉，除非题干确实在问那个朝代的史实。

    模型偶尔还是会把「「静夜思」是唐代谁写的」标成唐朝，这条规则不跟它讲道理。
    """
    n = 0
    for qid, ent in tags.items():
        it = items.get(qid)
        if not it:
            continue
        stem = it.get('stem') or ''
        topic = it.get('topic') or ''
        if topic not in ('诗词', '古文', '文学'):
            continue
        if any(w in stem for w in HIST_WORDS) and not any(w in stem for w in LIT_ONLY):
            continue
        for k in [k for k, f in ent.items() if f == '朝代']:
            ent.pop(k)
            n += 1
    return n


def set_tags(qid, tags):
    """人工改一道题的标签。页面上点掉/加上的都走这里，直接落盘。"""
    qid = str(qid).strip()
    if not qid:
        raise ValueError('没有题目 id')
    clean = {}
    for k, v in (tags or {}).items():
        k = str(k).strip()
        if not k or len(k) > 12:
            continue
        clean[k] = v if v in FACETS else '其他'
    table = load_tags()
    table[qid] = clean          # 空字典也要留下，表示「人工确认过：就是没有标签」
    _write_tags(table)
    return len(table)


def add_tags(qid, tags):
    """给已有题追加标签：只加不删，原有标签保留（2026-12-25 麻坡定）。

    入库新批次时撞库的题走这里：不新增重复题，把这一批的新标签补到库里
    对应的那道老题上，这样限定标签/专题抽题时也能抽到它。
    返回 True 表示有改动；标签本来就都有则不动盘、返回 False。
    """
    qid = str(qid).strip()
    if not qid:
        raise ValueError('没有题目 id')
    table = load_tags()
    old = table.get(qid)
    merged = dict(old) if isinstance(old, dict) else {}
    added = 0
    for k, v in (tags or {}).items():
        k = str(k).strip()
        if not k or len(k) > 12:
            continue
        val = v if v in FACETS else '其他'
        if merged.get(k) != val:
            merged[k] = val
            added += 1
    if not added:
        return False
    table[qid] = merged
    _write_tags(table)
    return True


def _write_tags(table):
    tmp = TAGS + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        json.dump(table, f, ensure_ascii=False, indent=0)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, TAGS)


def need_ai(item, tags):
    """已经打上的不用再问；明显跟专题无关的（纯计算、符号题）也跳过。"""
    if item['id'] in tags:
        return False
    stem = item.get('stem') or ''
    if len(stem) < 6:
        return False
    return True


def ask(batch, conf):
    user = '\n'.join('%d. %s' % (i, q['stem']) for i, q in enumerate(batch, 1))
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': user}],
                         conf=conf, temperature=0.1, max_tokens=900,
                         thinking=False, tag='tag-bank')
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON')
    return json.loads(m.group(0))


def run_ai(items, workers=8, batch=25):
    conf = ai_client.load()
    tags = load_tags()
    todo = [x for x in items if need_ai(x, tags)]
    print('需要模型补的 %d 道' % len(todo), flush=True)
    lock = threading.Lock()
    done = [0]

    def work(chunk):
        for attempt in range(2):
            try:
                rows = ask(chunk, conf)
                got = {}
                for r in rows:
                    i = int(r.get('i') or 0)
                    if 1 <= i <= len(chunk):
                        e = r.get('e') or {}
                        got[chunk[i - 1]['id']] = {
                            str(k).strip(): (v if v in FACETS else '其他')
                            for k, v in e.items() if str(k).strip()}
                with lock:
                    tags.update(got)
                    for q in chunk:
                        tags.setdefault(q['id'], {})
                    done[0] += len(chunk)
                    if done[0] % 250 < batch:
                        save_tags(tags)
                        print('  进度 %d/%d' % (done[0], len(todo)), flush=True)
                return
            except Exception as e:
                if attempt == 1:
                    print('  失败 %s' % str(e)[:60], flush=True)

    chunks = [todo[i:i + batch] for i in range(0, len(todo), batch)]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(work, chunks))
    items = {x['id']: x for x in items}
    cleaned = sanitize(tags, items)
    save_tags(tags)
    if cleaned:
        print('兜底摘掉 %d 个朝代标签' % cleaned)
    return tags


def main():
    items = banks()
    tags = load_tags()
    byid = {x['id']: x for x in items}

    # 把某些题的标签清掉，逼它重新打（改了口径之后用这个）
    if '--clear-facet' in sys.argv:
        facet = sys.argv[sys.argv.index('--clear-facet') + 1]
        n = 0
        for qid in list(tags):
            if any(f == facet for f in tags[qid].values()):
                tags.pop(qid)
                n += 1
        save_tags(tags)
        print('清掉 %d 道带「%s」的标签，等重打' % (n, facet))
    if '--rules' in sys.argv or not sys.argv[1:]:
        n = 0
        for x in items:
            if x['id'] in tags:
                continue
            hit = rule_tag(x.get('stem') or '')
            if hit:
                tags[x['id']] = hit
                n += 1
        save_tags(tags)
        print('规则命中 %d 道，累计 %d 道有标签 / 共 %d 道' % (n, len(tags), len(items)))
    if '--ai' in sys.argv:
        tags = run_ai(items)
        print('模型补完，累计 %d 道' % len(tags))
    if '--clean' in sys.argv:
        print('兜底摘掉 %d 个朝代标签' % sanitize(tags, byid))
        save_tags(tags)
    if '--report' in sys.argv:
        import collections
        cnt = collections.Counter()
        for v in tags.values():
            for k in v:
                cnt[k] += 1
        print('题量最多的 30 个实体：')
        for k, c in cnt.most_common(30):
            print('  %-10s %3d' % (k, c))


if __name__ == '__main__':
    main()
