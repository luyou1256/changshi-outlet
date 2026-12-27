# -*- coding: utf-8 -*-
"""开场那句。

原来固定是「看看你能答对几道。20 道题，答完对段位。」——
一句话太长，而且每期一样，看多了会腻。
现在备十来句短的，页面可以指定，不指定就随机。

pipeline 先把选中的那句写进 OPENING 环境变量，排帧和配音两个子进程都从那里读。
原来两边共用一句；现在封面要拿去当视频首图，「本期是」三个字多余，
所以封面走 cover_lines()（去掉前缀），配音仍走 speech()（念整句）。
"""
import os
import random
import re

# 2026-12-01 用户换的一批。原来那十句废弃。
# 用法变了：不再单独当开场，而是接在固定句式后面（只影响配音，封面不动）：
#   配音：本期是唐朝知识点快问快答，20题纯享版，测测看你还记得多少？
#   封面：唐朝知识点 / 20题纯享版
OPENINGS = [
    '测测看你还记得多少？',
    '测一下你的知识储备能答对多少题。',
    '看看你还能不能秒答？',
    '敢不敢来挑战一下一题不错？',
    '据说只有1%的人一题不错。',
    '测测看，你的知识有多少还给老师了？',
    '来看看你能过几关？',
    '试试看你退步了没有？',
]

COVER_ENV = 'OPENING_COVER'     # 封面那半句，和配音分开存

ENV = 'OPENING'

# 上封面用的断行。这几个字多的句子机器断不好，直接写死：
# 断在半句中间（「你的知识都还给 / 老师了吗」）读着别扭，封面上一眼就看出来。
LINES = {
    '测测看你的知识还剩几成？': ('测测看你的知识', '还剩几成？'),
    '你的知识都还给老师了吗？': ('你的知识', '都还给老师了吗？'),
    '试试看有几道能秒答？': ('试试看', '有几道能秒答？'),
}

def pick_fresh(recent=()):
    """从八句里挑一条，recent 里（最近两期用过的）排除掉。

    八句轮着用，两期不重复，观众连着看不会撞同一句。
    全被禁了就放开——宁可重复，也不能没得念。
    """
    ban = []
    for x in (recent or []):
        x = (x or '').strip()
        if x:
            ban.append(x)
    # 用「包含」而不是相等：历史里存的可能是整句
    # （「本期是唐朝…纯享版，测测看你还记得多少？」），也可能是短句本身。
    pool = [s for s in OPENINGS if not any(s in b for b in ban)]
    if not pool:
        pool = list(OPENINGS)
    return random.choice(pool)


def cn_num(n):
    """数字转中文：2→二、11→十一、20→二十、21→二十一。期号用。"""
    try:
        n = int(n or 1)
    except (TypeError, ValueError):
        n = 1
    n = max(1, n)
    D = '零一二三四五六七八九'
    if n < 10:
        return D[n]
    if n < 20:
        return '十' + (D[n % 10] if n % 10 else '')
    if n < 100:
        return D[n // 10] + '十' + (D[n % 10] if n % 10 else '')
    s = ''
    q, r = divmod(n, 1000)
    if q:
        s += D[q] + '千'
    b, r2 = divmod(r, 100)
    if b:
        s += D[b] + '百'
    t, o = divmod(r2, 10)
    if t:
        s += D[t] + '十'
    if o:
        s += D[o]
    return s


def compose(theme, n_items, tail='', sep='，', ep=1):
    """配音那一整句：固定句式 + 期号 + 随机短句。封面不用这个。

    第 1 期不加标记；第 2 期起念「…纯享版，第二期，测测看你还记得多少？」
    期号插在固定句式和随机短句之间——用户 2026-12-02 定的位置。
    """
    head = '本期是%s知识点快问快答|%d题纯享版' % (theme, n_items)
    parts = [head]
    if ep > 1:
        parts.append('第%s期' % cn_num(ep))
    if tail:
        parts.append(tail)
    return sep.join(parts)


def cover_head(theme, n_items, ep=1):
    """封面那半句（只到「纯享版」，不带短句）。

    第 2 期起在标题后加（二）——配音念「第二期」，封面写「（二）」。
    cover_text() 去掉「本期是」「快问快答」后，第一行就是「主题知识点（二）」。
    """
    suffix = ('（%s）' % cn_num(ep)) if ep > 1 else ''
    return '本期是%s知识点%s快问快答|%d题纯享版' % (theme, suffix, n_items)


NO_HEAD = '，。？！、；：）》」』”’…—'      # 不能落在行首
NO_TAIL = '（《「『“‘'                        # 不能落在行尾


def lines(value=None):
    """把这一句切成 1~2 行。

    自己写的句子机器断不好（「唐朝的事你 / 还记得吗」），所以支持手动断：
    输入时用 | 或 / 隔开，就按那个点断。
    """
    t = value or text()
    if re.search(r'[|｜/]', t):
        parts = [x.strip() for x in re.split(r'[|｜/]', t) if x.strip()]
        if len(parts) >= 2:
            return parts[:2]
    if t in LINES:
        return list(LINES[t])
    if len(t) <= 7:
        return [t]
    k = (len(t) + 1) // 2
    for d in (0, 1, -1, 2):
        j = k + d
        if 3 <= j <= len(t) - 2 and t[j] not in NO_HEAD and t[j - 1] not in NO_TAIL:
            k = j
            break
    return [t[:k], t[k:]]


def cover_text():
    """封面上的文字。

    配音念整句，首图要去掉两处：开头的「本期是」，还有「快问快答」四个字。
    2026-11-28 用户要求语音改成「本期是XX知识点快问快答，N题纯享版」，
    但封面还是「XX知识点 / N题纯享版」，那四个字只念不显示。
    """
    # 配音句现在带了一句随机短句（「本期是唐朝…纯享版，测测看你还记得多少？」），
    # 封面不能跟着变——画面维持只有「主题知识点 / N题纯享版」。
    # 所以封面优先读独立的 OPENING_COVER，没有才退回老逻辑。
    t = (os.environ.get(COVER_ENV) or '').strip() or text()
    t = re.sub(r'^\s*本期是', '', t)
    return t.replace('快问快答', '')


def cover_lines(value=None):
    """封面断行版本：断法和 lines() 一样，只是先去掉「本期是」。"""
    return lines(value if value is not None else cover_text())


def resolve(value=None):
    """选定一句并写回环境变量，供后续子进程继承。

    传进来的不一定在预置清单里——页面上可以自己写。规矩只有两条：
    空的就随机挑一句；太长的截到 24 字（两行 × 12 字，再多字号就压到看不清）。
    """
    v = (value if value is not None else os.environ.get(ENV) or '').strip()
    if not v:
        v = random.choice(OPENINGS)
    # 只在「随机挑的单句」时限制长度（封面两行 × 12 字）。
    # 拼接后的完整配音句有 28-36 字，截到 24 会把后半句短句整个切掉。
    if v in OPENINGS:
        v = v[:24]
    os.environ[ENV] = v
    return v


def text():
    """当前这一句。没被 pipeline 定过就随机挑一句。"""
    v = (os.environ.get(ENV) or '').strip()
    return v if v else random.choice(OPENINGS)


def speech():
    """念出来的版本：手动断行的竖线换成逗号，末尾补个句号。"""
    t = re.sub(r'[|｜/]', '，', text())
    return t if t.endswith(('？', '。', '！')) else t + '。'


if __name__ == '__main__':
    print('共 %d 句' % len(OPENINGS))
    for i, s in enumerate(OPENINGS, 1):
        print('  %2d. %s' % (i, s))
