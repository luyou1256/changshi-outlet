# -*- coding: utf-8 -*-
"""给这一期写发布文案：一行字 + 5 个标签。

结构是定死的（2026-11-27 麻坡定的，12-03 改第一行，12-25 改标签，2027-01-02 改成带主题词）：

    第一行：这一期配音念的完整开头语
    （空行）
    5 个标签 = 固定 #快问快答 #知识科普 + 1 个主题词（#世界之最）+ 2 个考点标签

第一行原来由代码拼成「开头语 + AI 写的钩子」，但文案那句跟视频里实际念的
往往不是同一句（文案生成时又随机挑了一次短句）。麻坡 12-03 要求：直接用
语音那一整句。服务端把出片时记下的 opening_speech 传进来，竖线换成逗号，
跟观众听到的完全一致。模型只写 2 个考点标签。
"""
import io
import os
import random
import re
import json

import ai_client
import opening

HERE = os.path.dirname(os.path.abspath(__file__))

# 题材名 -> 文案里怎么称呼
CAT_NAME = {
    '综合': '综合常识', '生活常识': '生活常识', '音乐': '经典金曲',
    '诗词': '古诗词', '世界之最': '世界之最', '历史': '历史',
    '地理': '地理', '物理': '物理', '科学': '科学常识',
    '人文历史': '人文历史', '法律经济': '法律经济', '地理国情': '地理国情',
    '时政': '时政', '家国小百科': '家国常识', '国情': '国情常识', '文化': '传统文化',
}

# 「答案」「真题」这类词会把内容划进学科培训，抖音那边对教育类有资质门槛。
# 常识答题用「知识点」「常识题」就行，别去蹭考试的词。
BAN = ('首先', '其次', '总之', '让我们一起', '干货满满', '建议收藏', '宝子们',
       '家人们', '一定要看到最后', '点赞关注', '本视频', '本期视频将', '综上所述',
       '答案', '真题', '考题', '押题', '标准答案')

# 旧钩子逻辑留下的常量。2026-12-03 第一行改用配音整句后已不再参与生成，
# 留着只是不想动那些还可能被别处引用的辅助函数。
HOOK_MAX = 15

# 2026-12-25 麻坡定：标签固定 3 个（#快问快答 #知识科普 #正能量）+ 2 个考点，
# 不要再带主题/专题词（#世界之最 这种）。模型只负责写 2 个考点标签。
# 2027-01-02 麻坡改：固定缩到 2 个（#快问快答 #知识科普，去掉 #正能量），
# 恢复主题词（用本期主题，如 #世界之最），模型仍只写 2 个考点标签。
FIXED_TAGS = ('快问快答', '知识科普')
POINT_TAG_N = 2

# 主题词做成标签前的清理：去掉 # 和空白，截掉太长/带标点的
def topic_tag(topic):
    t = re.sub(r'[#\s]+', '', (topic or '').strip())
    t = t.strip('，。、,.;；！!？?')
    return t if 0 < len(t) <= 12 else ''

SYS = '''你是抖音知识答题号的运营，给一期答题视频写 2 个「考点」标签。

固定标签（#快问快答 #知识科普）和本期主题词已经定好，不用你写。只输出 JSON：
{"tags": "#考点1 #考点2"}

考点标签的要求：
1 正好 2 个，以 # 开头、空格分隔，每个 2~8 个字。
2 贴着这期题目的实际考点写：可以写具体事物（考点是赵州桥就写 #赵州桥），
  也可以写考点类别（#地理知识、#历史人物、#生活常识），两条别重复。
3 不要写专题名/主题词（比如 #世界之最、#桥梁之最）——主题词代码会自己加，你写就重了。
4 不许出现「答案/真题/考题/押题」这类词——抖音把内容划进学科培训要有资质。
5 别写破折号，别堆一排同义词凑数。

只输出上面那个 JSON，不要解释，也不要输出其他字段。'''


def topics_of(items, limit=8):
    """挑几条题干当「这期考了什么」的线索，太长的不带。"""
    out = []
    for x in items:
        st = (x.get('stem') or '').strip()
        if 6 <= len(st) <= 26:
            out.append(st.rstrip('？?：:'))
        if len(out) >= limit:
            break
    return out


def build_prompt(items, category, topic=''):
    name = CAT_NAME.get(category, '综合常识')
    lines = []
    if topic:
        lines.append('本期专题：%s（主题词由系统加，标签里不要写这个专题名）。' % topic)
    lines.append('类别标签：%s（只是个标签，以实际考点分布为准）' % name)
    lines.append('题量：%d 道' % len(items))
    # 按实际题目统计考点，比下拉框上的题类可靠——换过题类没重出样题时，
    # 下拉框和题目会对不上，文案得跟着题目走
    cnt = {}
    for x in items:
        t = (x.get('topic') or '').strip()
        if t:
            cnt[t] = cnt.get(t, 0) + 1
    if cnt:
        top = sorted(cnt.items(), key=lambda kv: -kv[1])[:6]
        lines.append('实际考点分布：' + '、'.join('%s %d 题' % (k, v) for k, v in top))
    ts = topics_of(items)
    if ts:
        lines.append('考点举例（从里面提炼 2 个考点标签）：')
        lines += ['  - ' + t for t in ts]
    lines.append('只写 2 个考点标签，贴着上面的实际考点，别写成不相干的题材，也不要写专题名。')
    return '\n'.join(lines)


def clean(s):
    s = (s or '').strip()
    s = s.replace('——', '，').replace('—', '，').replace(' – ', '，')
    s = re.sub(r'!{2,}', '！', s)
    s = re.sub(r'\s+', ' ', s)
    return s.strip()


def norm_tags(s):
    tags = re.findall(r'#([^\s#]+)', s or '')
    seen, out = set(), []
    for t in tags:
        t = t.strip('，。、,.;；')
        if not t or t in seen:
            continue
        seen.add(t)
        out.append('#' + t)
    return ' '.join(out)


def answers_of(items):
    """本期所有正确答案的文本。

    用来挡一个模型改不掉的毛病：反问式钩子爱把答案直接说出来
    （「他本名真叫嬴政吗」），等于白送，观众不用看视频了。
    """
    out = set()
    for x in items:
        a = str(x.get('ans') or '').strip()
        opts = x.get('opts') or []
        txt = ''
        # ans 一般存选项字母，也见过直接存文本的
        if a and a.isalpha() and len(a) == 1:
            idx = ord(a.upper()) - 65
            if 0 <= idx < len(opts):
                o = opts[idx]
                txt = (o.get('v') if isinstance(o, dict) else str(o)) or ''
                txt = str(txt).strip()
        elif a and not a.isalpha():
            txt = a
        if 2 <= len(txt) <= 8:
            out.add(txt)
    return out


TAIL_JUNK = '的了呢吧啊吗是在和与把被就都很也还'


def clip_hook(s, n=HOOK_MAX):
    """超长兜底：截到 n 字，别把虚词和标点留在最后。

    模型有时就是压不下字数，硬重试三次还不如给它截一刀——用户能自己改，
    总比弹出「生成失败」强。
    """
    if len(s) <= n:
        return s
    cut = s[:n]
    while cut and cut[-1] in TAIL_JUNK:
        cut = cut[:-1]
    return cut.rstrip('，,、；;：: ')


def compose(head, hook):
    """把开场白和人话拼成第一行。

    开场白自带问号/感叹号时直接接，硬塞逗号会变成「你还记得多少？，全是…」。
    """
    head = (head or '').strip()
    hook = (hook or '').strip()
    if not head:
        return hook
    if head[-1] in '？?！!。':
        return head + hook.lstrip('，,')
    return head + '，' + hook


def head_for(topic, n):
    """选这一期用哪种开场白。

    有主题时六成走新版固定句式，四成从旧版随机抽——每期都同一句，
    连着发几十期容易被判批量同质内容。没主题时固定句式落不了地，只能抽旧的。
    """
    topic = (topic or '').strip()
    if topic and random.random() < 0.6:
        return 'fixed', '本期是%s知识点快问快答，%d题纯享版' % (topic, n)
    return 'old', random.choice(opening.OPENINGS)


def tail_speech(speech):
    """从配音整句里取出「随机开头语」那一小段。

    配音句是「本期是X知识点快问快答，N题纯享版[，第N期]，短句」，
    去掉前面固定部分，剩下的就是短句。取不出来返回空串。
    """
    t = re.sub(r'[|｜/]', '，', (speech or '').strip())
    if not t:
        return ''
    t = re.sub(r'^\s*本期是.*?知识点快问快答[，,]?\s*\d+\s*题纯享版[，,]?\s*', '', t)
    t = re.sub(r'^第[一二三四五六七八九十百零]+期[，,]?\s*', '', t)
    return t.strip()


def make(items, category='综合', conf=None, tries=4, topic='', speech=''):
    """三行文案：主题知识点快问快答N题 / 随机开头语 / 5 个标签。模型只写标签。

    2026-12-06 用户定的新结构。原来第一行是配音整句（固定句式+短句拼在一起），
    现在拆成两行：第一行只留固定部分，第二行单独放那句随机开头语。
    """
    conf = conf or ai_client.load()
    if not (conf.get('api_key') or '').strip():
        raise RuntimeError('还没填 API Key（右侧「设置」里填好再点）')
    topic = (topic or '').strip()
    name = topic or CAT_NAME.get(category, '综合常识')
    lead = '%s知识点快问快答%d题。' % (name, len(items))
    # 第二行优先用视频里实际念的那句，保证文案跟配音一致；
    # 还没出片、或整句里拆不出来，就现挑一句。
    hook = tail_speech(speech) or opening.pick_fresh()
    if any(w in (lead + hook) for w in BAN):
        raise RuntimeError('开头语里有不能用的词，先改开头语再写文案')
    msgs = [{'role': 'system', 'content': SYS},
            {'role': 'user', 'content': build_prompt(items, category, topic)}]
    last = ''
    for _attempt in range(tries):
        txt = ai_client.chat(msgs, conf=conf, temperature=0.9, max_tokens=200, timeout=120)
        m = re.search(r'\{[\s\S]*\}', txt)
        if not m:
            last = '模型没返回 JSON'
            continue
        try:
            d = json.loads(m.group(0))
        except Exception as e:
            last = 'JSON 解析失败：%s' % e
            continue
        raw = norm_tags(str(d.get('tags') or '')).split()
        # 固定 2 个打头，接着主题词（本期主题），模型写的里挑 2 个考点；
        # 模型若把固定词或主题词写回来，直接丢掉（主题词由代码加，不能重）。
        tt = topic_tag(topic)
        picked = []
        for tg in raw:
            nm = tg.lstrip('#')
            if nm in FIXED_TAGS or (tt and nm == tt):
                continue
            if tg not in picked:
                picked.append(tg)
            if len(picked) >= POINT_TAG_N:
                break
        if len(picked) < POINT_TAG_N:
            last = '考点标签只有 %d 个' % len(picked)
            continue
        head_tags = ['#' + t for t in FIXED_TAGS] + (['#' + tt] if tt else [])
        tags = ' '.join(head_tags) + ' ' + ' '.join(picked)
        return {'lead': lead, 'hook': hook, 'tags': tags,
                'head': hook, 'style': 'two-line', 'warn': ''}
    raise RuntimeError(last or '生成失败')


if __name__ == '__main__':
    import sys
    its = json.load(io.open(os.path.join(HERE, 'episode.json'), encoding='utf-8'))
    d = make(its, sys.argv[1] if len(sys.argv) > 1 else '综合',
             topic=sys.argv[2] if len(sys.argv) > 2 else '')
    print(d['lead'])
    print()
    print(d['tags'])
    print()
    print('（开头语用了 %s）' % d['head'])
