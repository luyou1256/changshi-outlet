"""找出「考同一件事」的题。

字面判重（pick.too_similar）在这类重复上完全失效，实测四对同考点题全被放行：

    玄武门之变中，李世民诛杀了哪位太子？   ←→  玄武门之变中，李世民亲自射杀了谁？
    下列哪件碑刻作品出自李世民之手？       ←→  唐太宗精擅书法，以何种书体写碑闻名后世？

共用一大半句子，但尾部不同、5-gram 重合不过半，被当成两道不同的题。观众看到的是
「这题我不是刚答过吗」。

所以这一层交给模型：只判断一件事——答完这道题获得的知识，是不是和另一道相同。
每组只留一道。
"""

import json
import re

import ai_client

SYS = '''你是中文快问快答题的选题编辑，任务是找重复。

给你两组题：A 组是已经出过的，B 组是刚生成的候选。
判断标准只有一条：**观众答完这道题，获得的知识是不是和另一道相同。**
- 同一事件、同一称号、同一部作品、同一个人物的同一个属性 → 算重复
- 同一件事的不同侧面 → 不算。（「谁怂恿他亲征」和「他被谁俘虏」是两个知识点）
- 只是用词不同、问法不同，但答案指向同一个事实 → 算重复

**先看答案，再看主角。** 判重复的唯一硬依据是「答案指的是不是同一个东西」：
- 答案相同或指的是同一实体 → 重复。例：问「辅佐哪个政权」答「蜀汉」，问「哪个朝代」答「蜀汉」。
- 答案不同、指的是不同事实 → **一律不算重复**，哪怕主角是同一个人、题材相同。

反例（这些都不是重复，别丢）：
- 「他辅佐刘备建立什么政权」（答蜀汉）× 「他最重要的身份」（答丞相）——两个不同事实
- 「他当过什么官职」（答丞相）× 「后人怎么称呼他」（答卧龙）——身份和称号是两回事
- 「他年轻时自比谁」（答管仲乐毅）× 「他和诸葛瑾什么关系」（答兄弟）——完全不同

**不要因为「都围绕同一个人」就判重复。** 一个主题出二十道题，主角当然全是同一个人，
这是正常的，不是重复。

B 组里只要有和 A 组重复的，就要丢掉；B 组内部互相重复的，只留一道。

只输出 JSON，不要解释：{"drop":[2,5,7]}
drop 里写 B 组的编号。没有重复就返回 {"drop":[]}。
'''

# 全灭复核时追加的口径：把「疑似」和「确定」分开，只丢确定重复的
STRICT = '''
上面这批候选，你判成了全部重复。再核对一遍，这次只丢**确定**重复的：
答案是同一个具体事实（同一个人名、同一部书名、同一个制度名、同一个年份）
才算重复。只是题材相近、问法类似、但答案不同的，保留。
仍然是全部重复就照实返回全部编号，不要为了凑数留下重复题。
'''


def _fmt(items):
    out = []
    for i, x in enumerate(items, 1):
        opts = x.get('opts') or []
        if opts and isinstance(opts[0], dict):
            opts = [o.get('v') for o in opts]
        ans = x.get('ans') or ''
        if ans in 'ABCD' and opts and len(opts) >= 4:
            ans = opts['ABCD'.index(ans)]
        line = '%d. %s' % (i, x['stem'])
        if ans:
            line += '（答案：%s）' % ans
        out.append(line)
    return '\n'.join(out)


def _ask(user, conf, extra=''):
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': user + extra}],
                         conf=conf, temperature=0.1, max_tokens=400,
                         thinking=False, timeout=90, tag='考点去重')
    m = re.search(r'\{[\s\S]*\}', txt)
    return json.loads(m.group(0)).get('drop') or []


MAX_A = 14      # A 组最多给模型看这么多条


def _klass(a, b):
    """两条题目的字面重合度，只用来排相关度。"""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def _pick_a(existing, cands, limit=MAX_A):
    """A 组按「和候选最像」挑，不要全塞。

    A 组是「本期已选 + 库里同主题全部题」，一口气十二三条全塞进去，
    模型看不过来就开始乱判——实测诸葛亮补题：拿 19 条去比 6 条候选，
    把「刘备称帝后诸葛亮担任的最高行政职务」判成了和「扇子是什么材料」重复，
    6 道候选删掉 4 道。所以先按字面接近度挑最像的几条给它比。
    """
    ex = list(existing or [])
    if len(ex) <= limit:
        return ex
    ref = ' '.join((x.get('stem') or '') for x in cands)
    scored = [(-_klass(ref, x.get('stem') or ''), i, x) for i, x in enumerate(ex)]
    scored.sort(key=lambda t: (t[0], t[1]))
    return [x for _, _, x in scored[:limit]]


# 同一期内部用：比「换问法」更严一档
SAME_EPISODE = """
这次这批题要放进同一期视频里连着播。除了「答案是不是同一个事实」，
再加一条：**观众连着答两道，会不会觉得「刚才不是问过吗」？**
- 同一件事换了个问法（「草船借箭是向谁借的」× 「大雾智取箭矢的典故叫什么」）
  → 算重复，删掉后一道
- 同一部作品问两个不同细节（《出师表》是写给谁的 × 《出师表》里「卑鄙」什么意思）
  → 不算重复，都留
- 同一个人的身份和称号（他是丞相 × 后人叫他卧龙）→ 不算重复

只输出 JSON：{"drop":[编号]}
"""


def prune(cands, existing=()):
    """从 cands 里挑出重复的，返回要丢掉的序号集合（1 起，对应 cands 的顺序）。

    existing 是本期已经选好的题（只作为「别撞它」的参照，不会被丢掉）。
    任何异常都返回空集：宁可留一道重复，也别因为判重失败把整批题扔了。
    """
    if not cands:
        return set()
    ex = _pick_a(existing, cands)
    if existing and len(ex) < len(existing):
        print('   [去重] 参照题 %d 条，取最相关的 %d 条'
              % (len(existing), len(ex)))
    a = _fmt(ex) if ex else '（无）'
    b = _fmt(cands)
    user = 'A 组（已选进本期）：\n%s\n\nB 组（新候选）：\n%s' % (a, b)

    conf = dict(ai_client.load())
    conf['model'] = 'deepseek-chat'     # 这个别名不推理，省输出 token

    try:
        drop = _ask(user, conf, SAME_EPISODE if not existing else '')
        # 全灭复核：整批判重复时模型多半在偷懒（同主角就一刀切）。
        # 再问一遍，只有答案指向同一个具体事实才丢。
        if drop and len(drop) >= len(cands) and len(cands) >= 4:
            try:
                drop2 = _ask(user, conf, STRICT)
                print('   [去重] 首轮判全灭（%d 道），复核后丢 %d 道'
                      % (len(cands), len(drop2)))
                drop = drop2
            except Exception:
                pass
    except Exception:
        return set()

    out = set()
    for k in drop:
        try:
            k = int(k)
        except Exception:
            continue
        if 1 <= k <= len(cands):
            out.add(k)
    return out
