# -*- coding: utf-8 -*-
"""按主题自动出题：抓资料 → 提知识点 → 出题 → 校验 → 出候选。

    python make_topic.py 苏轼 --n 12           只出候选，不入库
    python make_topic.py 苏轼 --n 12 --save    直接入库并打标签

三条硬底线：
  1. 每道题必须带原文摘句，且摘句能在词条里找到——找不到就是编的，直接丢。
  2. 答案不能是主题词本身（苏轼专场里问「苏轼字什么」答案苏轼，等于送分）。
  3. 出完过一遍口味规则（taste.py），踩规则的丢掉。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 抓词条走的是 powershell。服务是用 pythonw 起来的，没有控制台，
# 不给这个标志的话每抓一个词条就弹一个黑窗口（用户实测：生成样题时连环弹）。
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0

MAKE_STATUS = os.path.join(HERE, '_make_status.json')


def mark(**kw):
    """把补题进度写进状态文件。

    服务端起这个子进程时把 stdout 丢进了 DEVNULL，429 / 抓词条失败 / 一道题都没过
    这些情况用户完全看不见，只会反复拿到 pick.py 那句「全库只有 N 道」。
    有了这个文件，服务端就能把真实原因拼进提示。
    """
    try:
        d = {}
        if os.path.exists(MAKE_STATUS):
            d = json.load(io.open(MAKE_STATUS, encoding='utf-8'))
        d.update(kw)
        d['ts'] = time.time()
        json.dump(d, io.open(MAKE_STATUS, 'w', encoding='utf-8'), ensure_ascii=False)
    except Exception:
        pass


import ai_client
import dedup
import pick
import taste


def _hide():
    """子进程隐藏窗口。

    不用 CREATE_NO_WINDOW：那个标志起的 python 子进程，在服务/worker 里
    跑几次之后会一律返回退出码 5（ACCESS_DENIED）。STARTUPINFO + SW_HIDE
    是标准做法，实测没有这个问题。
    """
    if os.name != 'nt':
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    return si


PROXY = 'http://127.0.0.1:7897'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
UA_HEADERS = {
    'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9',
    'Accept': 'application/json, text/plain, */*',
}


# ---------------- 抓资料 ----------------

WIKI_CACHE = os.path.join(HERE, '_wiki_cache.json')


def _cache_get(key):
    try:
        d = json.load(io.open(WIKI_CACHE, encoding='utf-8'))
        v = d.get(key)
        return v if isinstance(v, list) and len(v) == 2 else None
    except Exception:
        return None


def _cache_put(key, title, text):
    """抓到的词条存本地。

    维基按 IP 限流，连着抓几个词条就全线 429（实测连抓 8 次后彻底封）。
    同一主题反复生成/补题很常见，缓存能挡掉绝大部分重复请求。
    """
    try:
        try:
            d = json.load(io.open(WIKI_CACHE, encoding='utf-8'))
        except Exception:
            d = {}
        d[key] = [title, text]
        json.dump(d, io.open(WIKI_CACHE, 'w', encoding='utf-8'),
                  ensure_ascii=False)
    except Exception:
        pass


def fetch_wiki(title: str) -> str:
    """抓中文维基词条正文。

    三条路实测过（2026-12-01，同一个词条「司马迁」）：
      curl                     → 成功 3541 字节
      powershell WebClient     → 429「We suspect this request is automated」
      python urllib + 代理 UA  → 429 同上
    以前是反过来的（powershell 能过、python 直连被拦），维基换了检测策略。
    所以现在首选 curl（Windows 10+ 自带 System32\\curl.exe），powershell 留作兜底。
    结果都写成 UTF-8 文件再读回来，避开控制台编码问题。
    """
    tmp = os.path.join(HERE, '_wiki.tmp.json')
    if os.path.exists(tmp):
        os.remove(tmp)
    _hit = _cache_get(title)
    if _hit:
        return _hit[0], _hit[1]
    url = ('https://zh.wikipedia.org/w/api.php?action=query&prop=extracts'
           '&explaintext=1&format=json&redirects=1&titles=')

    def via_curl():
        # -f：4xx/5xx 时直接返回非 0，别把错误页写进文件（否则 json 解析才报错，
        #     看不出真实原因）；--retry：代理偶发 SSL 握手失败，重试就好了。
        return subprocess.run(
            ['curl', '-fsS', '--retry', '2', '--retry-delay', '1',
             '--max-time', '45', '-x', PROXY,
             '-H', 'User-Agent: ' + UA,
             '-H', 'Accept-Language: zh-CN,zh;q=0.9',
             url + urllib.parse.quote(title), '-o', tmp],
            capture_output=True, timeout=150, startupinfo=_hide(),
            encoding='utf-8', errors='replace')

    def via_ps():
        ps = (
            "$wc = New-Object System.Net.WebClient\n"
            "$wc.Proxy = New-Object System.Net.WebProxy('%s')\n"
            "$wc.Encoding = [System.Text.Encoding]::UTF8\n"
            "$wc.Headers.Add('User-Agent','%s')\n"
            "$wc.Headers.Add('Accept-Language','zh-CN,zh;q=0.9')\n"
            "$u = '%s' + [uri]::EscapeDataString('%s')\n"
            "$wc.DownloadString($u) | Set-Content -LiteralPath '%s' -Encoding UTF8\n"
        ) % (PROXY, UA, url, title, tmp)
        # encoding/errors 必须显式给：环境里带着 PYTHONUTF8=1，text=True 会按 UTF-8
        # 去解 powershell 的 GBK 输出，中文报错直接抛 UnicodeDecodeError，
        # 表现为「抓取失败：无输出」（那个异常在线程里，主流程看不到原因）。
        return subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                               '-Command', ps], capture_output=True, timeout=150,
                              startupinfo=_hide(), encoding='utf-8', errors='replace')

    def valid():
        """文件存在、能解析成 JSON、且带 query 字段，才算抓到了。"""
        try:
            with io.open(tmp, encoding='utf-8-sig') as f:
                return 'query' in json.load(f)
        except Exception:
            return False

    r = via_curl()
    if not valid():
        if os.path.exists(tmp):
            os.remove(tmp)
        r2 = via_ps()
        if not valid():
            msg = (r.stderr or '').strip() or (r2.stderr or '').strip() or '无输出'
            # 429 是维基按 IP 限流，跟网络无关，换词条/重试都没用。
            # 技术报错用户看不懂，说清楚「等一会儿」比抛 curl 原文有用。
            if '429' in msg:
                raise RuntimeError(
                    '维基百科在限流（429），短时间内抓得太频繁了。'
                    '等几分钟再试；已经抓过的词条有缓存，不受影响。')
            raise RuntimeError('抓取失败：%s' % str(msg)[:200])
    d = json.load(io.open(tmp, encoding='utf-8-sig'))
    os.remove(tmp)
    pages = d['query']['pages']
    p = list(pages.values())[0]
    text = p.get('extract') or ''
    if len(text) < 2000:
        raise RuntimeError('词条太短（%d 字），可能没这个词条或被抓到摘要' % len(text))
    _t = p.get('title') or title
    _cache_put(title, _t, text)
    return _t, text


# ---------------- AI 两步 ----------------

POINTS_SYS = '''你是中文快问快答题目的命题策划。给你一篇维基百科词条全文，从中挑出适合做选择题的知识点。

**按难度分三档出题，不要按固定题号对号入座。**
观众要的是「越往后越难」，不是「第 7 题必须考重大转折」。同样考制度，
问「他推行过什么政策」是 easy，问「这项政策针对哪类人」就是 mid——
档位看难度，不看题材。

easy（容易，看过几条科普就答得上）出 6-8 条
  朝代、身份、称号、最出名的功绩、最有名的作品或工程、最熟的人物关系
mid（中等，记得住还要分辨得清）出 10-12 条
  制度政策、代表成果、重大转折、易混事件、易混人物、成语典故、
  具体细节、时间先后、成果归属
hard（偏难，要知人论世）出 3-4 条
  时代背景、当时影响、后世影响、历史地位、争议事件、评价分歧

**同一个维度可以出多条，只要考的不是同一个事实。** 「制度」可以有三条，
分别考三项不同的制度；但「推恩令」不能既问它是什么、又问它针对谁——
观众看来那是同一道题。**这是补题能不能补到的关键**：不要每次都从最出名的那几个点里挑。

**easy 档里的朝代、身份、称号必须各出一条**，point 照这个格式写（XX 换成人名）：
  「XX是哪个朝代的？」 「XX最重要的身份是什么？」 「后人常称XX为什么？」
答案是「西汉」「皇帝」「汉武大帝」这种看起来太简单的东西——这就是要的。
它不算「送分题」，跟「答案等于主题名」是两回事，别拿下面那条规则把它们挡了。

**难度是硬门槛。** 每条都要自问：一个上过中学历史课、刷过几条科普短视频的人，
有没有可能答得上来？只有专门研究这个人物的人才答得出的，一律不选。
反例（不要）：「考成法主要针对哪类对象」「某学者批评他性格有何不足」
正例（可以）：「张居正推行的是哪项赋税改革」「他与谁并称」

其他要求：
1. 每个知识点必须是原文里明确写过的事实，并原样摘出一句依据（quote），不许改写、不许推断。
2. 每条标三个字段：
   - band：easy / mid / hard（难度档，见上面）
   - type：题材，从这组词里选一个——朝代、身份、称号、功绩、制度、成果、转折、关系、
     易混、典故、细节、时间、归属、背景、影响、地位、争议。**必须填**，
     漏了会被当成「其他」，同类型超过两条就被丢掉。
   - level：A = 普通人基本都知道 / B = 听过但容易记混 / C = 偏冷。**easy 档不要标 C**。
3. 有争议的事实可以选，但只认最通行那一说，并在 point 里加 "disputed": true。
4. 避开以人名、地名本身为答案的知识点（会变成送分题）。

只输出 JSON 数组，不要任何解释：
[{"point":"知识点一句话","band":"easy","type":"身份","level":"A","disputed":false,"quote":"原文依据句，照抄"}]
'''

# 学科/题材类（唐诗、化学、成语）：有维基词条、能摘原文做依据，
# 但不能套人物那套「朝代/身份/称号/庙号」的骨架——那对学科毫无意义。
# 按题材自己的维度（代表作、体裁、概念、常见考点）自由列。
POINTS_SUBJECT_SYS = '''你是中文快问快答题目的命题策划。给你一篇主题词条正文，
围绕这个主题挑出适合做四选一题目的知识点。

**这是学科/题材主题，不是人物传记，也不是一个历史人物。**
绝对不要出下面这类题（它们是人物骨架，套到学科上完全没意义）：
- 「XX 是哪个朝代的」 「XX 最重要的身份是什么」
- 「XX 被称为什么时期」 「后人怎么称呼 XX」
- 「XX 上承/下传了什么」 「XX 与什么并举」
「唐诗」「化学」这种是被研究的**一门学问**，本身没有朝代、没有身份、没有称号。
要问就问这门学问里面具体的东西：代表作、名句、体裁、概念、人物、发现。

以「唐诗」为例，该出的是：
- 代表诗人与其代表作（《静夜思》是谁写的）
- 名句出处（「举头望明月」出自哪首诗）
- 体裁常识（绝句、律诗各几句；五言、七言怎么分）
- 流派与并称（初唐四杰、大李杜、小李杜）
- 时代分期（初唐、盛唐、中唐、晚唐各有什么特点）
- 常见考点（某句的下一句、某字的读音或意思）

以「化学」为例，该出的是：元素符号、常见物质组成、基本概念（化合价、氧化还原）、
典型反应、生活化学常识、重要化学家与发现。

硬要求：
1. 每个知识点必须是词条原文里明确写过的，原样摘一句依据（quote），不许改写、不许推断。
2. 每条标 type（维度）：代表作、名句、体裁、流派、分期、概念、人物、常识、其他。
   必须填，漏了会被当成「其他」，同类型超过几条就会被丢掉。
3. 每条标 level：A = 中学就学过 / B = 听过但容易记混 / C = 偏冷。
4. 一题只考一个点，答案要具体（一首诗名、一个人名、一个概念）。
5. 不要问只有专门研究者才答得出的细节：第几卷、第几首、某学者的具体评价。

只输出 JSON 数组，不要解释：
[{"point":"《静夜思》的作者是李白","type":"代表作","level":"A","quote":"原文依据句，照抄"}]
'''


# 主题模式：像「世界之最」「中国之最」「世界纪录」这种，维基上没有对应词条，
# 但常识本身是确定的。不抓原文，直接让模型按主题列知识点，
# 依据让它自己写明「这个事实是什么」，后面由独立的一次复核判断真假。
POINTS_TOPIC_SYS = '''你是中文快问快答题目的命题策划。用户给一个主题（比如「世界之最」「中国之最」
「地理之最」），你要围绕它列出可以在四选一题目里考的知识点。

**只出**这个主题真正包含的东西。以「世界之最」为例，就是珠穆朗玛峰最高、尼罗河最长、
马里亚纳海沟最深、撒哈拉沙漠最大这类「全世界范围内的第一名」，
不是「哪个城市的 GDP 最高」这种局部或时政的数据。

硬要求：
1. point 一句话写清这个知识点，要把答案写进去（便于核准）。
   例：「世界上最高的山峰是珠穆朗玛峰」「世界上最长的河流是尼罗河」
2. fact 写成一句可以独立核对的事实陈述，要具体：**名称 + 数字**。
   例：「珠穆朗玛峰海拔 8848.86 米」「尼罗河全长约 6670 公里」
3. 只出**公认的、稳定的**事实。不要出：
   - 会变的（最高建筑、最长桥、人口最多城市、GDP 排名）
   - 有争议的（什么叫「世界最大湖」取决于算不算里海）
   - 需要专门查资料的（某年某月谁破的记录）
4. 每条标 category：地形 / 水文 / 气象 / 生物 / 人文 / 天文 / 其他
5. 每条标 level：A = 中学就学过 / B = 听过但容易记混 / C = 偏冷

只输出 JSON 数组，不要解释：
[{"point":"世界上最高的山峰是珠穆朗玛峰","fact":"珠穆朗玛峰海拔 8848.86 米","category":"地形","level":"A"}]
'''


POINTS_SLOT_SYS = '''你是中文快问快答题目的命题策划。给你一篇维基百科词条全文，从中挑出适合做选择题的知识点。

**按下面二十个位置来找，一个位置一条，编号从小到大。** 这个编号就是出题顺序：
1 最基础，观众一开口就答得上；20 最难。换成任何人物都按这个骨架走——
皇帝有庙号、称号、即位；医生有朝代、身份、称号（药圣）、代表著作。没有的位置跳过。

第一层 身份与标签（最容易）
 1 朝代/时期 —— 他属于哪个朝代
 2 核心身份 —— 皇帝 / 医学家 / 诗人 / 改革者
 3 称号评价 —— 后人给的称号：千古一帝、药圣、天可汗、诗仙

第二层 核心事迹（基础识记，答案唯一）
 4 最著名功绩 —— 统一六国 / 著《本草纲目》 / 开创贞观之治
 5 重要制度或政策 —— 郡县制、推恩令（没有就跳过）
 6 代表性成果 —— 著作、工程、典章
 7 重大转折事件 —— 玄武门之变、巫蛊之祸（即位、起兵、夺位都算）
 8 关键人物关系 —— 与李斯是君臣、与李建成是兄弟、与吕不韦是师生

第三层 关键细节与辨析
 9 易混事件辨析 —— 这件事是他做的，还是另一个名人做的
 10 易混人物辨析 —— 这个人和他到底什么关系
 11 成语或典故关联 —— 哪个典故出在他身上
 12 具体细节 —— 某项措施、某部著作的具体内容
 13 时间先后 —— 他和另一个名人谁在前
 14 成果归属辨析 —— 某部作品或成果是不是他的

第四层 时代背景与影响（知人论世）
 15 时代背景 —— 他身处什么样的时代
 16 当时影响 —— 他的作为改变了什么
 17 后世影响 —— 影响延续到哪个方面
 18 历史地位 —— 历史上通常怎么概括他

第五层 争议与多面性（最难，但答案必须具体）
 19 争议事件 —— 哪件事至今有争议
 20 评价分歧 —— 后世评价主要在哪个点上分歧

**第 1-3 槽必须出，不许跳过。** point 照这个格式写（XX 换成人名）：
 1「XX是哪个朝代的？」 2「XX最重要的身份是什么？」 3「后人常称XX为什么？」
答案是「明朝」「医学家」「药圣」这种看起来太简单的东西——这就是要的。
它不算送分题，跟「答案等于主题名」是两回事。

**一题只考一个点。**「他是哪朝人、什么身份」是两问，拆成两条。

**难度是硬门槛。** 每条自问：上过中学、刷过几条科普视频的人答得上吗？
只有专门研究这个人物的人才答得出的，一律不选。

其他要求：
1. 每个知识点必须是原文里明确写过的事实，原样摘一句依据（quote），不许改写、不许推断。
2. 每条标 type（题材）：朝代、身份、称号、功绩、制度、成果、转折、关系、易混、典故、
   细节、时间、归属、背景、影响、地位、争议。
3. 每条标 level：A = 普通人基本都知道 / B = 听过但容易记混 / C = 偏冷。
4. 有争议的事实只认最通行那一说，加 "disputed": true。
5. 避开以人名、地名本身为答案的知识点。

只输出 JSON 数组，不要任何解释：
[{"point":"知识点一句话","slot":1,"type":"朝代","level":"A","disputed":false,"quote":"原文依据句，照抄"}]
'''

KW_SYS = '''你是中文快问快答题目的命题策划。给你一篇维基百科词条，围绕用户指定的关键词出知识点。

**只出和这些关键词直接相关的事实，别的不出。** 每个关键词至少两条。
- 一条只考一个点，答案要具体（一个人名、一部书名、一个制度名）
- 事实必须是原文里明确写过的，原样摘一句依据（quote），不许推断
- 每条标 band：easy（大众都知道）/ mid（听过但容易记混）/ hard（偏冷）；
  再标 type（题材：身份、称号、功绩、制度、事件、人物、典故、影响等）和
  level（A/B/C）
- 同一个关键词可以出两条，只要考的不是同一个事实

只输出 JSON 数组，不要任何解释：
[{"point":"知识点一句话","band":"easy","type":"称号","level":"A","disputed":false,"quote":"原文依据句，照抄"}]
'''

KW_TOPIC_SYS = '''你是中文快问快答题目的命题策划。用户给一个主题（比如「世界之最」）和几个关键词，
围绕这些关键词列知识点。这个主题没有维基词条，靠你自己的常识写，不需要摘原文。

**只出和关键词直接相关的事实，别的不出。** 每个关键词至少一条。
- 一条只考一个点，答案要具体（一座山、一条河、一个国家、一种动物）
- fact 写一句可独立核对的事实陈述，要有名称+数字，比如「马里亚纳海沟最深处约 11034 米」
- 每条标 band：easy（大众都知道）/ mid（听过但容易记混）/ hard（偏冷），
  再标 type（维度：地形、水文、气象、生物、人文、天文、其他）和 level（A/B/C）
- 不要出会变的（最高建筑、最长桥、人口排名）或有争议的（什么叫最大湖）

只输出 JSON 数组，不要解释：
[{"point":"世界上最深的海沟是马里亚纳海沟","band":"easy","type":"地形","level":"A","fact":"马里亚纳海沟最深处约 11034 米"}]
'''


DYNASTY_SYS = '''你是中文快问快答题目的命题策划。给你一篇维基百科词条全文，围绕一个朝代或历史时期，
挑出适合做四选一选择题的知识点。

**按难度分三档出题，不要按固定题号对号入座。**
朝代题和人物题不一样：人物问「他是谁、做了什么」，朝代问「何时、什么制度、发生了什么」。
观众要的是越往后越难，不是「第 9 题必须考人物归属」。

easy（容易，课本常识，扫一眼就答得上）出 7-9 条
  朝代名、建立者、都城、最核心的政治制度、最出名的事件、最有名的文化成果
mid（中等，记得住还要分得清）出 10-12 条
  选官/军事/赋税制度、转折事件、改革与战争、人物归属、事件归属、制度二选一、
  成果归属、朝际辨析、经济特点、商贸城市或商帮、思想文学科技
hard（偏难，要评价和归因）出 3-4 条
  时代特征、对后世的影响、历史地位、衰亡主因、评价分歧

**同一个维度可以出多条，只要考的不是同一个事实。**「制度」可以有三条，
分别考选官、军事、赋税；但「科举制」不能既问它是什么、又问它考什么——
观众看来那是同一道题。**这是补题能不能补到的关键**：不要每次都从最出名的那几个点里挑。

某个维度这个朝代确实没有对应内容（比如明朝没有对外港口），换同档的另一个维度，
别空着。

**这个主题以前出过的题会在下面列出来，不许重复它们的考点。**
同一个维度这一期抽「废除丞相」，下一期就该抽「内阁」——档位不变，内容要换。

**硬要求：**
1. 每个知识点必须是原文里明确写过的事实，原样摘一句依据（quote），不许改写、不许推断。
2. 难度是硬门槛：上过中学历史课的人要答得上。**不要考具体年份、年号、第几次、第几卷**，
   用事件名、人物名、制度名、著作名代替数字。
3. 每条标三个字段：
   - band：easy / mid / hard
   - type：题材，从这组词里选一个——定位、开国、都城、制度、事件、改革、人物、归属、
     辨析、经济、商贸、文化、特征、影响、衰亡。**必须填**，漏了会被当成「其他」，
     同类型超过四条就被丢掉。
   - level：A = 课本常识 / B = 听过但容易记混 / C = 偏冷。**easy 档不要标 C。**
4. **一题只考一个点。**「开国皇帝是谁、原本身份是什么」是两问，必须拆成两条。
5. 有争议的表述只认最通行那一说，标 "disputed": true。
6. 不做主观题和开放题。
7. 避开以朝代名本身为答案的知识点（会变成送分题）。

只输出 JSON 数组，不要任何解释：
[{"point":"知识点一句话","band":"easy","type":"定位","level":"A","disputed":false,"quote":"原文依据句，照抄"}]
'''

# 判断输入的是朝代/时期还是人物。命中朝代词的走六维度框架，否则走人物九维度。
DYNASTIES = ('夏', '商', '西周', '东周', '春秋', '战国', '秦', '西汉', '东汉', '汉',
             '三国', '西晋', '东晋', '晋', '南北朝', '隋', '唐', '五代', '北宋', '南宋',
             '宋', '辽', '西夏', '金', '元', '明', '清', '民国', '新文化')


def prior_questions(theme, limit=60):
    """这个主题以前出过的题（历史期 + 题库存量），用来让 AI 避开。

    只按主题匹配：「唐朝」不跟「宋朝」比。用户说得对，跨主题去重没意义，
    还会把正常的题砍掉。
    """
    theme = (theme or '').strip()
    out = []
    if not theme:
        return out

    def same(a):
        a = (a or '').strip()
        return bool(a) and (a == theme or a in theme or theme in a)

    try:
        eps = json.load(io.open(os.path.join(HERE, 'history.json'),
                                encoding='utf-8')).get('episodes') or []
        for e in reversed(eps):
            if not same(e.get('topic')):
                continue
            for x in (e.get('items') or []):
                s = (x.get('stem') or '').strip()
                if s and s not in out:
                    out.append(s)
            if len(out) >= limit:
                return out[:limit]
    except Exception:
        pass
    try:
        for x in dedup.load_bank():
            if not same(x.get('src')):
                continue
            s = (x.get('stem') or '').strip()
            if s and s not in out:
                out.append(s)
            if len(out) >= limit:
                break
    except Exception:
        pass
    return out[:limit]


def slot_of(p):
    """五层结构的编号，1-20；拿不到就返回 0。"""
    try:
        return int(str(p.get('slot') or 0).strip())
    except Exception:
        return 0


BAND_DIFF = {'easy': 0, 'mid': 1, 'hard': 2}
# 模型偶尔会写中文或别的写法，统一认一下，否则整批知识点归不进任何档、
# 一道题都出不来（实测过一次：8 条全是 easy 却一条没进候选）
BAND_ALIAS = {'easy': 0, '易': 0, '简单': 0, '容易': 0, 'low': 0,
              'mid': 1, 'medium': 1, '中': 1, '中等': 1, 'normal': 1,
              'hard': 2, '难': 2, '困难': 2, '高': 2, 'high': 2}


def band_of(p):
    """难度档：读 band 字段，没有就返回 None。

    2026-11-28 起人物题不再固定二十个槽位，改成三档自由选题。原因是槽位
    和题材死绑之后，同一个槽位只能出一个事实，补第二轮必然和库里撞——
    李世民攒了 77 道题，其中「他是哪个朝代的」重复了三次，补题永远 0 入库。
    """
    b = str(p.get('band') or '').strip().lower()
    return BAND_ALIAS.get(b)


def slot_diff(p, kind='person'):
    """难度档。优先读 band；老数据（只有 slot）按编号折算。

    老编号：人物 1-8 易 / 9-14 中 / 15-20 难；朝代 1-8 易 / 9-17 中 / 18-20 难。
    """
    b = band_of(p)
    if b is not None:
        return b
    s = slot_of(p)
    if s <= 0:
        # 主题类 / 学科类的知识点只有 level（A/B/C），没有 band 也没有 slot。
        # 这里不兜一层的话，补题指定「只要 easy 档」时 _by[0] 里一条都没有，
        # _order 直接为空，一道题都不出、账面上还显示「0 道可用」——
        # 用户实测「世界第一」补题就是 0 道（日志：档位分布 {'缺': 18}）。
        lv = str(p.get('level') or '').strip().upper()
        if lv in ('A', 'B', 'C'):
            return {'A': 0, 'B': 1, 'C': 2}[lv]
        return None
    if kind == 'dynasty':
        if s <= 8:
            return 0
        return 1 if s <= 17 else 2
    if s <= 8:
        return 0
    return 1 if s <= 14 else 2


# 主题类：不是「一个人」，也不是「一个朝代」，而是一类常识的集合。
# 这些词后面的路完全不抓维基（抓不到），靠模型按主题列知识点。
TOPIC_HINTS = ('之最', '纪录', '记录', '排行', '大全', '榜单', '盘点',
               '世界第一', '中国第一', '地理之最', '百科', '常识')

# 学科/题材类：有维基词条，但不该套人物二十格（人物骨架要「朝代/身份/称号」，
# 对「唐诗」「化学」完全不对路）。这类走自由知识点，靠词条原文做依据。
SUBJECT_HINTS = ('诗', '词', '曲', '赋', '散文', '小说', '古文', '文言',
                 '化学', '物理', '数学', '生物', '地理', '天文', '医学',
                 '科技', '发明', '成语', '俗语', '典故', '文学', '艺术',
                 '音乐', '绘画', '书法', '戏曲', '建筑', '天文', '哲学')
# 但「李白的诗」这种仍然是人物——带了具体人名就不算学科主题。
# 判据放在 classify 里：先排除明显是人名的短词。


def classify_theme(theme):
    """dynasty / topic / person。

    宁可漏判成人物，也别把人物误判成朝代——人物框架里也能出「时代背景」，
    朝代框架却会把人物拆散。主题类只看明显的词，判错了还有兜底：
    抓词条失败时也会自动转成主题模式。
    """
    t = (theme or '').strip()
    if not t or t in ('现代', '当代', '现在'):
        return 'person'
    if any(k in t for k in TOPIC_HINTS):
        return 'topic'
    # 学科/题材类：词里带学科词，且不是「某人的诗/传」这种人名短语
    if len(t) <= 8 and any(k in t for k in SUBJECT_HINTS):
        # 「李白诗选」「苏轼的词」这类，人名在前，仍按人物走
        if not any(t.startswith(nm) for nm in ('李白', '杜甫', '苏轼', '白居易',
                                               '王维', '李清照', '辛弃疾', '陆游')):
            return 'subject'
    if t in DYNASTIES or t.endswith(('朝', '代', '时代', '时期', '年间', '之治', '之乱')):
        return 'dynasty'
    for d in DYNASTIES:
        if len(d) >= 2 and t.startswith(d):
            return 'dynasty'
    return 'person'


FACTS_SYS = '''给你一个历史人物的维基词条，抽三样东西。只输出 JSON，不要解释：

{"dynasty":"朝代名","identity":"身份词","title":"称号"}

- dynasty：他属于哪个朝代，写一个词，如「西汉」「唐朝」。有东西汉就写清楚是哪个。
- identity：他最重要的身份，一个词，如「皇帝」「医学家」「诗人」「改革家」。
- title：后人给他的称号，一个词。**必须专属于他**，不能把别人的称号安过来：
  秦始皇→千古一帝、汉武帝→汉武大帝、李世民→天可汗、李时珍→药圣、
  李白→诗仙、杜甫→诗圣、关羽→武圣、王羲之→书圣。
  没有公认称号、或者不确定，就填空字符串，**别硬编、别借别人的**。

要求：这三样都必须是词条里写过的，或者大众公认的。拿不准就留空。
'''

# 模板题用的选项池。正确答案从词条里抽，干扰项从这儿随机拿。
DYNASTY_POOL = ['夏朝', '商朝', '周朝', '秦朝', '西汉', '东汉', '西晋', '东晋',
                '南北朝', '隋朝', '唐朝', '五代十国', '北宋', '南宋', '元朝',
                '明朝', '清朝']
IDENTITY_POOL = ['皇帝', '医学家', '诗人', '文学家', '军事家', '政治家', '思想家',
                 '科学家', '画家', '书法家', '教育家', '航海家', '天文学家',
                 '数学家', '改革家']
TITLE_POOL = ['千古一帝', '汉武大帝', '天可汗', '药圣', '诗仙', '诗圣', '兵圣',
              '书圣', '画圣', '医圣', '词圣', '曲圣', '谋圣', '亚圣', '至圣',
              '草圣', '茶圣', '武圣']

# 有明确主人的称号。AI 抽称号老张冠李戴（把「千古一帝」安给汉武帝），
# 有登记的当场核对，对不上就丢掉这一题。
TITLE_OWNER = {
    '千古一帝': '秦始皇', '始皇帝': '秦始皇',
    '汉武大帝': '汉武帝',
    '天可汗': '李世民', '唐太宗': '李世民',
    '药圣': '李时珍', '医圣': '张仲景',
    '诗仙': '李白', '诗圣': '杜甫', '诗佛': '王维', '诗鬼': '李贺',
    '词圣': '苏轼', '曲圣': '关汉卿',
    '书圣': '王羲之', '草圣': '张旭', '画圣': '吴道子',
    '兵圣': '孙武', '谋圣': '张良', '武圣': '关羽', '亚圣': '孟子', '至圣': '孔子',
    '茶圣': '陆羽',
}


def synthetic_questions(theme, text, rng=None):
    """用模板造第 1-3 题：朝代、身份、称号。

    AI 提知识点时从不主动给这三条——维基词条里没有「汉武帝是西汉皇帝」这种完整句子，
    而我们的硬规则是「必须摘一句原文依据」，它就宁可不提。所以这三题单独抽事实、
    代码套模板，绕过那条规则。
    """
    import random as _rd
    rng = rng or _rd
    try:
        facts = ask(FACTS_SYS, '主题：%s\n\n词条摘录：\n%s' % (theme, text[:5000]), 300)
    except Exception as e:
        print('  模板题：抽事实失败', str(e)[:60])
        return []
    if not isinstance(facts, dict):
        return []
    out = []

    def build(slot, ask_text, ans, pool, kind_name, expl):
        ans = (ans or '').strip()
        if not ans or len(ans) > 8:
            return
        # 解析短于 12 字，抽题侧 pool_filter 会直接丢掉（判据是「解析得说人话」）。
        # 模板题硬编码的「X 属于 Y。」只有 8 字，于是每期第一道「哪个朝代」
        # 入库了却永远抽不到——用户看到的开场就不是朝代题了。
        expl = (expl or '').strip()
        if len(expl) < 12:
            expl = '%s这道题选%s。' % (expl, ans)
        others = [x for x in pool if x != ans]
        rng.shuffle(others)
        opts = others[:3] + [ans]
        rng.shuffle(opts)
        out.append({'stem': ask_text, 'opts': opts,
                    'ans': 'ABCD'[opts.index(ans)], 'expl': expl,
                    'level': 'A', 'slot': slot, 'band': 'easy', 'type': kind_name,
                    'quote': '', 'point': ask_text, 'synthetic': True})

    d = (facts.get('dynasty') or '').strip()
    build(1, '%s是哪个朝代的？' % theme, d, DYNASTY_POOL, '朝代',
          '%s是%s时期的人物，因此选%s。' % (theme, d, d))
    i2 = (facts.get('identity') or '').strip()
    build(2, '%s最重要的身份是什么？' % theme, i2, IDENTITY_POOL, '身份',
          '%s最重要的身份是%s。' % (theme, i2))
    t3 = (facts.get('title') or '').strip()
    # 称号对不上主人就别出这题：宁可少一道，不能把「千古一帝」安给汉武帝
    owner = TITLE_OWNER.get(t3)
    if owner and owner not in theme and theme not in owner:
        print('  模板题：称号「%s」属于%s，不是%s，丢掉这一题' % (t3, owner, theme))
        t3 = ''
    build(3, '后人常称%s为什么？' % theme, t3, TITLE_POOL, '称号',
          '后人常以「%s」称呼%s。' % (t3, theme))
    return out


QUESTION_SYS = '''你是中文快问快答题目的命题编辑。根据一个知识点和它的原文依据，出一道四选一选择题。

硬要求：
1. 题干一句话，15-25 字。不许出现「大约/左右/可能/大概/差不多」。
2. 四个选项必须同类、长度接近（2-7 字）。三个干扰项要确实错误，且不能是同一事实的另一种说法。
3. 不要「以上都对」「不知道」「其他」这类废选项。
4. 答案不能是主题词本身。
5. 解析 18-34 字，讲清为什么是这个答案，不要写「本题考查」。
6. 严禁用「死」字，要表达就用「享年」「终老」「去世」。
7. 只有当知识点明确标了「有争议」时，才在解析末尾加一句「另有一说认为是X」。
   普通知识点不要写「另有一说」「有观点认为」「一般认为」这类措辞——
   答案就是确定的，加这些只会让观众觉得这题没定论。
8. 不要问只有专门研究者才答得出的细节：具体的法令条款名、某位学者的具体评价、
   某著作的第几卷、第几次。题干要停在中学课本那个层次。
9. 只输出 JSON：{"stem":"","opts":["","","",""],"ans":"A","expl":""}
'''


def parse_json(s: str):
    s = (s or '').strip()
    s = re.sub(r'^```(?:json)?|```$', '', s, flags=re.M).strip()
    m = re.search(r'[\[{][\s\S]*[\]}]', s)
    if not m:
        raise ValueError('没有 JSON：%s' % s[:80])
    return json.loads(m.group(0))


def ask(sys_prompt, user, max_tokens=2500):
    # deepseek-flash 会把输出预算全用在思考上、正文交白卷；chat 这个别名不推理，稳
    conf = dict(ai_client.load())
    conf['model'] = 'deepseek-chat'
    txt = ai_client.chat([{'role': 'system', 'content': sys_prompt},
                          {'role': 'user', 'content': user}],
                         conf=conf, temperature=0.3, max_tokens=max_tokens,
                         thinking=False, timeout=180)
    return parse_json(txt)


# ---------------- 校验 ----------------

def norm(s):
    return dedup.norm(s)


def quote_in_source(quote, source):
    """摘句必须真的在原文里。AI 编依据是最大的风险，这是唯一硬校验。"""
    q = norm(quote)
    if len(q) < 8:
        return False
    return q in norm(source)


FACT_CHECK_SYS = '''你是常识核对员。下面是一批「世界之最」这类主题的事实陈述，
逐条判断真假。只看事实本身对不对，不管出题好坏。

判 false 的门槛要高：只有你**确定它写错了**（数字错、对象错、把别的纪录安错了）才判 false。
- 数字有细微出入但量级对（如「约 8848 米」和「8848.86 米」）→ 算对
- 说法有多种口径（什么叫「最大湖」）→ 算对，别抬杠
- 你只是不确定、没把握 → 算对（宁可留一道可疑题，也别把对的删了）

只输出 JSON：{"bad":[{"i":编号,"why":"错在哪，一句话"}]}
没有错的就返回 {"bad":[]}
'''


def fact_check(items, conf=None):
    """主题模式的独立事实复核：一批 fact 一起判真假，返回认为有错的序号（1 起）。

    没有维基原文时，quote_in_source 那条硬校验就失效了。这一层是替代品：
    换一次调用、换一个提问角度，让模型只盯「这个事实对不对」。
    任何异常都返回空集——宁可留题，别因为核对失败把整批扔了。
    """
    if not items:
        return set()
    lines = []
    for i, x in enumerate(items, 1):
        lines.append('%d. %s' % (i, (x.get('fact') or x.get('point') or '').strip()))
    user = '\n'.join(lines) + '\n\n逐条判断上面每条事实陈述对不对。'
    try:
        c = dict(ai_client.load())
        c['model'] = 'deepseek-chat'     # 不推理，快且省
        txt = ai_client.chat([{'role': 'system', 'content': FACT_CHECK_SYS},
                              {'role': 'user', 'content': user}],
                             conf=c, temperature=0, max_tokens=600,
                             thinking=False, timeout=90, tag='事实复核')
        m = re.search(r'\{[\s\S]*\}', txt)
        bad = json.loads(m.group(0)).get('bad') or []
        out = set()
        for b in bad:
            try:
                k = int(b.get('i'))
            except Exception:
                continue
            if 1 <= k <= len(items):
                out.add(k)
                print('   事实有误：%s（%s）'
                      % ((items[k - 1].get('fact') or '')[:30], (b.get('why') or '')[:30]))
        return out
    except Exception as e:
        print('   事实复核跳过（%s）' % str(e)[:50])
        return set()


def add_theme_rules(prompt_block, theme):
    return prompt_block + '\n- 答案不能是「%s」本身' % theme


# 同一个地方/同一个人的不同叫法。选项里同时出现两个，等于给了两个正确答案。
# 实测诸葛亮那道「刘备托孤的地点是？」，答案写「永安」、干扰项里又有「白帝城」——
# 白帝城就是永安（今重庆奉节），观众选哪个都说得通。
ALIAS = (
    {'永安', '白帝城'}, {'长安', '西安'}, {'洛阳', '东都'},
    {'建康', '南京'}, {'临安', '杭州'}, {'汴梁', '开封', '大梁'},
    {'江陵', '荆州'}, {'成都', '益州'}, {'许昌', '许都', '许'},
    {'北平', '北京'}, {'金陵', '南京'}, {'会稽', '绍兴'},
)


def alias_conflict(opts):
    """选项里存在「同一实体的两个名字」就返回那一组。"""
    for g in ALIAS:
        hit = [o for o in opts if o in g]
        if len(hit) >= 2:
            return hit
    return None


def check_question(q, theme, source, rules_block, index=None, topic_mode=False,
                   kind_hint=''):
    """返回 (是否通过, 原因)。

    topic_mode=True 时（世界之最这类），没有维基原文可对：
    - 跳过 quote_in_source，改由 fact_ok() 做独立复核
    - 跳过「答案不能是主题本身」——主题是一类常识，答案当然不会等于「世界之最」
    """
    stem = (q.get('stem') or '').strip()
    opts = [str(x).strip() for x in (q.get('opts') or [])]
    ans = (q.get('ans') or '').strip().upper()
    expl = (q.get('expl') or '').strip()
    quote = (q.get('quote') or '').strip()

    if not stem or len(stem) < 6 or len(stem) > 40:
        return False, '题干长度不合适'
    if len(opts) != 4 or any(not o for o in opts) or len(set(opts)) != 4:
        return False, '选项不合法'
    if max(len(o) for o in opts) > 8:
        return False, '选项太长'
    if ans not in ('A', 'B', 'C', 'D'):
        return False, '答案字母无效'
    _ac = alias_conflict(opts)
    if _ac:
        return False, '选项里有两个名字指同一个地方：%s' % '/'.join(_ac)
    if not (12 <= len(expl) <= 46):
        return False, '解析长度不合适'
    if not topic_mode:
        if not quote_in_source(quote, source):
            return False, '依据在原文里找不到（可能是编的）'
    else:
        # 主题模式：q['fact'] 是模型自己写的事实陈述，由后面一次独立复核判真假。
        # 这里只挡住明显不完整的。
        if len((q.get('fact') or '').strip()) < 8:
            return False, '事实陈述太短，没法核对'

    # 学科主题不能出人物骨架题。prompt 里已经明令禁止，但模型有惯性，
    # 实测「化学最重要的身份是什么」「化学因连接物理被称为什么」还是会冒出来。
    # 这里再硬拦一道：题干里出现「是哪个朝代的 / 最重要的身份 / 后人称…为什么」就丢。
    if kind_hint == 'subject':
        _st = stem.replace(' ', '')
        # 骨架题 = 拿学科名当主语去问「它是什么朝代/什么身份/什么称号」。
        # 关键是主语必须是主题本身，否则会误伤正经题——
        # 实测「拥有相同质子数的同一类原子被称为什么」（问的是「元素」的定义）
        # 被一刀切拦掉过。
        _subj = _st.startswith(theme) or _st.startswith('「' + theme) or _st.startswith('「' + theme + '」')
        _bones = ('是哪个朝代', '什么朝代', '什么身份', '什么时期',
                  '上承', '下启', '并举')
        if _subj:
            # 主语是主题本身时，放宽到这些词——因为学科名后面跟的「身份/称号/朝代」
            # 一定是骨架题。实测「化学最重要的身份是什么」里「什么身份」匹配不上，
            # 中间隔着个「是」，所以直接用「身份」这种宽词。
            _bones += ('被称为什么', '称为什么', '尊为什么', '被尊为', '誉为',
                       '身份', '朝代', '称号', '地位')
        if _subj:
            for _b in _bones:
                if _b in _st:
                    return False, '学科主题不该出人物骨架题（%s）' % _b

    # 答案是主题词本身（主题模式不适用：主题是一类常识，不是具体答案）
    if not topic_mode:
        fake = {'ans': ans, 'opts': [{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(opts)]}
        if pick.answer_is_theme(fake, theme):
            return False, '答案就是主题本身（送分）'

    hits = taste.check(stem, opts)
    if hits:
        return False, '踩规则：' + ','.join(h['id'] for h in hits)

    # 反复补同一主题时最容易撞车，必须对一遍现有题库
    if index is not None:
        dup = dedup.find(index, stem)
        if dup and dup[0][3] >= 0.85:
            return False, '与库里已有题重复：%s' % (dup[0][1] or '')[:18]

    return True, ''


# ---------------- 主流程 ----------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('topic')
    ap.add_argument('--n', type=int, default=12, help='要出几道')
    ap.add_argument('--points', type=int, default=0, help='提多少个知识点（默认按 n 的 2 倍）')
    ap.add_argument('--save', action='store_true', help='直接入库并打标签')
    ap.add_argument('--keywords', default='',
                    help='围绕这些关键词出题，逗号分隔（补题用）')
    ap.add_argument('--bands', default='',
                    help='只出这几档，逗号分隔：easy,mid,hard（补题用）')
    ap.add_argument('--avoid', default='',
                    help='本期已出的题（JSON 文件），生成后按考点去重，别和它们撞')
    args = ap.parse_args()

    theme = args.topic.strip()
    bands = [b for b in (args.bands or '').split(',') if b in BAND_DIFF]
    keywords = [k.strip() for k in (args.keywords or '').split(',') if k.strip()]
    mark(topic=theme, phase='开始', ok=False, added=0, error='')
    n_want = args.n
    # 知识点要比题目多一倍：C 级会跳过、踩规则的会丢、重复的会合并，
    # 出口只剩一半左右。上限 36 是为了别把输出预算撑爆（一道题约 3 秒）。
    # 人物题是二十个槽位，一个知识点只出一题，想凑满一期至少得提三十个；
    # 朝代题六个维度，两倍就够
    _k = classify_theme(theme)
    # 小批量补题别提 30 个知识点，出题调用是按知识点逐个跑的，一环扣一环地慢
    n_points = args.points or (min(40, max(n_want * 2, 18)) if _k != 'dynasty'
                               else min(36, max(n_want * 2, 12)))
    if keywords:
        n_points = min(n_points, max(6, len(keywords) * 3))
    kind = classify_theme(theme)

    _kn = {'dynasty': '朝代', 'topic': '主题', 'person': '人物',
           'subject': '学科'}.get(kind, '人物')
    print('主题：%s（按%s题出）' % (theme, _kn))
    mark(phase='抓资料')
    title, text = '', ''
    if kind != 'topic':
        # 人名和维基词条名经常对不上：康熙的词条叫「康熙帝」、李世民叫「唐太宗」。
        # 直接抓「康熙」只有 1412 字的摘要，判定「词条太短」后会降级成主题模式，
        # 二十格清单就没了——实测康熙因此只出得动 10 道。
        # 所以抓不到时按常见后缀再试一轮，别急着降级。
        _cands = [theme]
        if kind == 'person':
            for suf in ('帝', '皇帝', ' 帝'):
                if not theme.endswith(suf):
                    _cands.append(theme + suf.strip())
        _err = None
        for _nm in _cands:
            try:
                title, text = fetch_wiki(_nm)
                if _nm != theme:
                    print('  词条名对不上，改用「%s」抓到 %d 字' % (_nm, len(text)))
                mark(phase='提知识点')
                print('词条：%s（%d 字）' % (title, len(text)))
                _err = None
                break
            except Exception as e:
                _err = e
        if _err is not None:
            # 抓不到词条就转主题模式，别把「词条太短」这种技术话甩给用户。
            # 很多主题（世界之最、中国之最）本来就没有对应词条。
            print('  抓词条没成功（%s），改按主题出' % str(_err)[:40])
            kind = 'topic'
    if kind == 'topic':
        title, text = theme, ''
        mark(phase='提知识点')
        print('  按主题出题：不抓维基，直接让模型列知识点')

    index = dedup.build_index(dedup.load_bank())
    print('题库 %d 道参与查重' % len(index))

    # 1. 提知识点
    print('\n[1/3] 提知识点…')
    rules_block = taste.prompt_block()
    if kind == 'topic':
        user = ('主题：%s\n\n请列出 %d 个知识点。\n'
                '这些是流传很广的常识，不需要引用原文，但 fact 要写具体（名称+数字）。'
                % (theme, n_points))
    else:
        user = ('主题：%s\n\n词条全文：\n%s\n\n请挑出 %d 个知识点。'
                % (theme, text[:12000], n_points))
    # 同一主题以前出过的题：让 AI 知道哪些考点已经用掉，同一个位置换内容
    prior = prior_questions(theme)
    if prior:
        if kind in ('topic', 'subject'):
            # 主题类的知识面窄，只丢一句「不要重复考点」模型是不听的——
            # 实测「世界第一」：给了 20 道历史题，AI 列的 18 条里仍有 8 条
            # 原样撞库（最高峰、最长河、最深海沟、最大洋）。
            # 这里把话说死，并且明确要求「换一个『最』字后面的名词」。
            user += ('\n\n【这些考点已经出过了，一条都不许再出】\n'
                     + '\n'.join('- ' + s for s in prior)
                     + '\n\n注意：「最X的Y」里只要 Y 已经被上面用掉，就别再出它。'
                       '比如上面有「最高的山峰」「最长的河流」，你就不能再出'
                       '「最高的山」「最长的河」，也不能换个形容词重出同一个 Y。'
                       '请换一个全新的 Y（去查别的领域：天文、气象、生物、人文、'
                       '人体、材料、交通），而且优先挑上面完全没碰过的类别。')
        else:
            user += '\n\n【这个主题以前出过的题，不要重复考点】\n' + \
                    '\n'.join('- ' + s for s in prior)
        print('  历史题 %d 道，已交给 AI 避开' % len(prior))
    if keywords:
        user += ('\n\n【这一轮围绕这些关键词出题】%s\n'
                 '每个关键词至少出一条知识点，挑它最出名的那个事实（比如「天可汗」'
                 '就出「西域诸国尊称他为什么」）。关键词相关的凑够就行，不用凑满二十条。'
                 % '、'.join(keywords))
        print('  本轮关键词：%s' % '、'.join(keywords))
    if bands:
        # 补题：这一轮只要指定档位，别的档出了也用不上
        user += ('\n\n【这一轮只补 %s 档】只给 %s 档的知识点，其它档不要。'
                 % (' / '.join(bands), ' / '.join(bands)))
        print('  本轮只要 %s 档' % '/'.join(bands))
    try:
        # 关键词模式用专门的 prompt：二十条结构太长，关键词指令挂在末尾会被忽略
        # （实测 24 条知识点里只有 2 条和关键词相关）
        # 关键词用专属 prompt；补题（带 --bands）用分档 prompt；
        # 第一遍出题用二十位清单，这样开场顺序是「身份→事迹→辨析→背景→争议」
        if keywords:
            # 主题类没有维基原文，用 KW_SYS 会要求摘 quote，而主题类过滤按 fact 判，
            # 结果是 0 条知识点（实测「世界第一」+关键词：带 fact 的知识点 0 条）
            _sys = KW_TOPIC_SYS if kind == 'topic' else KW_SYS
        elif kind == 'topic':
            _sys = POINTS_TOPIC_SYS
        elif kind == 'subject':
            _sys = POINTS_SUBJECT_SYS
        elif kind == 'dynasty':
            _sys = DYNASTY_SYS
        elif bands:
            _sys = POINTS_SYS
        else:
            _sys = POINTS_SLOT_SYS
        points = ask(_sys, user, 4000)
    except Exception as e:
        print('提知识点失败：', str(e)[:150])
        mark(phase='结束', ok=False, error='提知识点失败：' + str(e)[:150])
        return
    if not isinstance(points, list):
        points = points.get('points') or []
    if kind == 'topic':
        # 主题模式没有原文可摘，每条带一句 fact（名称+数字）当依据。
        # 缺 fact 的直接丢：后面要靠它做事实复核。
        good = [p for p in points if p.get('point') and p.get('fact')]
        print('  带 fact 的知识点 %d 条' % len(good))
    else:
        good = [p for p in points if p.get('point') and p.get('quote')]
    # 人物题按五层结构的编号排：1-3 身份、4-8 事迹、9-14 辨析、15-18 背景、19-20 争议。
    # 编号本身就是从易到难，排序后出题顺序 = 排题顺序。
    good.sort(key=lambda p: (slot_diff(p, kind) if slot_diff(p, kind) is not None else 9,
                             slot_of(p) or 99))
    # 关键词模式下只留提到这些词的知识点。AI 常顺手多给几条无关的，
    # 不筛的话配额会先被它们占满。命中太少就不筛，总比一道都出不来强。
    if keywords:
        _hit = [p for p in good
                if any(w in ((p.get('point') or '') + (p.get('quote') or '')
                             + (p.get('fact') or '')) for w in keywords)]
        if len(_hit) >= 1:
            good = _hit
            print('  关键词命中 %d 条知识点' % len(_hit))
        else:
            # 一条都没有，说明词条里没有这些词对应的事实。继续往下跑只会
            # 生成一堆无关的题，再被查重全部筛掉——白等一分多钟。
            msg = ('关键词「%s」在词条里找不到可用的原文依据，换个说法试试'
                   '（用更常见的事件名或人名）' % '、'.join(keywords))                   if kind not in ('topic', 'subject') else \
                  ('关键词「%s」没出成知识点，换几个更常见的说法试试'
                   % '、'.join(keywords))
            print('  ' + msg)
            mark(phase='结束', ok=False, error=msg)
            return
    print('  档位分布：%s' % {k: sum(1 for x in good if (x.get('band') or '缺') == k)
                             for k in set((x.get('band') or '缺') for x in good)})
    print('  提到 %d 个，可用的 %d 个（A %d / B %d / C %d）'
          % (len(points), len(good),
             sum(1 for p in good if p.get('level') == 'A'),
             sum(1 for p in good if p.get('level') == 'B'),
             sum(1 for p in good if p.get('level') == 'C')))

    # 朝代题原来按六维度轮转取，防止 AI 把前几个维度排满。
    # 现在改成二十槽结构，槽位本身就是均匀铺开的，轮转反而会把
    # 按 slot 排好的从易到难顺序重新打乱——直接删掉。

    # 2. 出题
    print('\n[2/3] 出题…')
    cands, fails = [], []
    # 三题模板题打头阵：1 朝代、2 身份、3 称号，正好是最容易的三道。
    # 只给人物题用：学科/主题套这三问会出「化学最重要的身份是什么？」
    # 「唐代是哪个朝代的？」这种烂题（2026-12-20 用户实遇，已清库）。
    _syn = []
    if kind == 'person':
        _syn = synthetic_questions(theme, text)
        # 模板题只有三种固定问法，同一主题跑第二遍必然一模一样。库里已经有就不再出，
        # 否则会攒出三条「李世民是哪个朝代的？」——实测库里真的有三条。
        # 只比题干字面不够：AI 出的题换个问法就能混过去，实测诸葛亮库里
        # 攒下两条 slot2（「最重要的身份」和「被后世尊为哪一领域的代表」）。
        # 所以同一个 slot 在库里已经有题，这个位置就整个跳过。
        _bank = dedup.load_bank()
        _have = {(x.get('stem') or '').strip() for x in _bank}
        _slots_have = {x.get('slot') for x in _bank
                       if x.get('slot') and theme in ((x.get('stem') or '') + (x.get('src') or ''))}
        _syn = [q for q in _syn
                if q['stem'].strip() not in _have and q.get('slot') not in _slots_have]
        cands.extend(_syn)
        print('  模板题 %d 道（库里已有的已剔除）' % len(_syn))
    type_count = {}
    # 模板题也是题，题材要占额度，不然「身份」能出三条（上限 2）
    for q in _syn:
        type_count[q.get('type')] = type_count.get(q.get('type'), 0) + 1
    # 人物题维度多，同一类型两道就够；朝代题维度少，硬卡两道会凑不满一期。
    # 这条配额的前提是 type 字段有区分度：抗战这类主题 AI 把所有题都打成
    # 「人文」，类型塌成一种时「每类最多 4 道」=「全期最多 4 道」，补题直接
    # 卡死（2026-12-03 实测：主循环出 4 道后全被这条砍掉）。
    # 所以先数这批知识点里有几种类型：只有一种就说明字段没区分度，关掉配额；
    # 两种以上才按每类上限卡。防重复改由生成侧的「答案去重」+ 语义去重承担。
    _type_kinds = {(p.get('type') or p.get('category') or '其他') for p in good}
    cap_type = {'dynasty': 4, 'topic': 4, 'subject': 4}.get(kind, 2)
    if len(_type_kinds) <= 1:
        cap_type = 999
        print('  知识点只有 1 种类型（%s），类型配额不启用'
              % (next(iter(_type_kinds)) if _type_kinds else '未标注'))
    else:
        print('  知识点类型 %d 种，每类最多 %d 道' % (len(_type_kinds), cap_type))

    # 按档配额取：只按顺序从头取，n_want 小的时候永远轮不到 hard 档
    # （实测朱元璋 18 题 hard 为 0）。四成易、四成中、两成难。
    _by = {0: [], 1: [], 2: []}
    for p in good:
        _b = slot_diff(p, kind)
        _by[_b if _b in (0, 1, 2) else 1].append(p)
    _want = {BAND_DIFF[b] for b in bands} if bands else {0, 1, 2}
    _order = []
    if bands:
        # 只要指定档：均分额度，剩下的按档顺序补
        _per = max(1, n_want // max(1, len(_want)))
        for _b in sorted(_want):
            _order.extend(_by[_b][:_per])
        for _b in sorted(_want):
            _order.extend(_by[_b][_per:])
    else:
        _quota = [int(n_want * 0.4), int(n_want * 0.4), 0]
        _quota[2] = n_want - _quota[0] - _quota[1]
        for _b in (0, 1, 2):
            _order.extend(_by[_b][:_quota[_b]])
        # 某档知识点不够就从本档剩下的补，别让配额空着
        for _b in (0, 1, 2):
            _order.extend(_by[_b][_quota[_b]:])

    if not _order:
        # 知识点一条都没进队列：多半是补题指定的档位和知识点的档位对不上。
        # 静默出 0 道最坑——用户只看到「0 道可用」，不知道是档位问题。
        _have = {i: len(v) for i, v in _by.items() if v}
        msg = ('知识点一条都没进队列（要 %s 档，实际有 %s）'
               % ('/'.join(bands) or '全部',
                  '、'.join('%s:%d' % ({0: '易', 1: '中', 2: '难'}[k], v)
                            for k, v in sorted(_have.items())) or '空'))
        print('  ' + msg)
        fails.append(('—', msg))

    # 清单模式按 slot 排序：配额是从各档里取，取完顺序会乱，
    # 而 1-20 的编号本身就是「由浅入深」的顺序
    if not bands and not keywords and any(p.get('slot') for p in _order):
        _order.sort(key=lambda p: (slot_of(p) or 99))

    # 模板题已经先塞进 cands 了，它不该占普通题的名额。
    # 原来这里的判据是 len(cands) >= n_want，补题要 6 道、模板出 3 道，
    # 于是普通题只出 3 道就停；而考点去重又会把跟库里重复的模板撞题删掉，
    # 最后一道不剩（实测诸葛亮补题：18 个知识点只出了 3 道，全被删光）。
    # 还要多出一些余量：考点去重要删掉和库里撞的，删完得能从剩余知识点接着补，
    # 不然 4 道候选删掉 3 道就只剩 1 道（实测诸葛亮补题出 4 道、删 3 道）。
    _cap = n_want + len(_syn) + max(4, n_want)
    for i, p in enumerate(_order, 1):
        if len(cands) >= _cap:
            break
        # easy 档标成 C 就说明这条其实不简单，跳过；mid / hard 档允许 C ——
        # 难档本来就该有冷一点的内容，全砍掉一期就凑不满。
        _bd = slot_diff(p, kind)
        if p.get('level') == 'C' and _bd == 0:
            fails.append((p.get('point'), 'C 级太冷，跳过'))
            continue
        # 同一类型最多 2 道：prompt 里要求过，这里再硬卡一次。
        # 主题模式的 prompt 给的是 category（地形/水文/…），不是 type，
        # 不映射的话全落到「其他」，两道就把这一批卡死（实测 24 条只出 2 道）。
        ptype = p.get('type') or p.get('category') or '其他'
        if type_count.get(ptype, 0) >= cap_type:
            fails.append((p.get('point'), '类型「%s」已经 %d 道了' % (ptype, cap_type)))
            continue
        flag = ''
        if p.get('disputed'):
            flag = '\n注意：这个知识点有争议，选项里只放最通行的那一种说法，另一种写进解析末尾。'
        _src = p.get('fact') if kind == 'topic' else p.get('quote')
        _tail = '' if kind == 'topic' else '- 答案不能是「%s」本身' % theme
        u = ('主题：%s\n知识点：%s\n类型：%s\n事实陈述：%s\n\n出题硬约束：\n%s%s%s'
             % (theme, p.get('point'), ptype, _src, rules_block,
                ('\n' + _tail) if _tail else '', flag))
        try:
            q = ask(QUESTION_SYS, u, 600)
        except Exception as e:
            fails.append((p.get('point'), '生成失败 %s' % str(e)[:40]))
            continue
        q['quote'] = p.get('quote') or p.get('fact') or ''
        q['fact'] = p.get('fact') or ''
        q['point'] = p.get('point')
        q['level'] = p.get('level')
        q['slot'] = p.get('slot')
        q['band'] = p.get('band')
        q['type'] = ptype
        # AI 常漏句末标点，补上，不然念出来像半句话
        q['stem'] = (q.get('stem') or '').strip()
        if q['stem'] and not q['stem'].endswith(('？', '?', '。', '！', '…')):
            q['stem'] += '？'
        ok, why = check_question(q, theme, text, rules_block, index,
                                 topic_mode=(kind == 'topic'), kind_hint=kind)
        # 只用 ASCII：这行输出被重定向进日志文件，服务从 Popen 起的子进程
        # 继承的 stdout 编码不一定是 utf-8（实测在 GBK 控制台下抛
        # UnicodeEncodeError，整轮补题直接崩掉、一道都没入库）。
        print('  %2d. %-30s %s' % (i, (q.get('stem') or '')[:28], 'OK' if ok else 'X ' + why))
        if ok:
            cands.append(q)
            type_count[ptype] = type_count.get(ptype, 0) + 1
        else:
            fails.append((p.get('point'), why))
        time.sleep(0.3)

    # 主题模式没有维基原文，quote_in_source 那条硬校验用不了。
    # 这里补一层独立的事实复核：把候选的 fact 集中判一遍真假，错的直接删。
    # 这是主题模式唯一的「答案对不对」保障，不能省。
    if kind == 'topic' and cands:
        print('\n[事实复核] %d 道候选' % len(cands))
        _bad = fact_check(cands)
        if _bad:
            cands = [q for i, q in enumerate(cands, 1) if i not in _bad]
            print('   删掉 %d 道，剩 %d 道' % (len(_bad), len(cands)))
        else:
            print('   没有发现错误')

    # 考点去重：字面判重拦不住「同一件事换个问法」（实测四对同考点题全部放行，
    # Jaccard 只有 0.13-0.39，全在 0.56 的门槛下面）。
    # A 组要放「本期已抽到的」+「库里同主题的全部题」——只放前者不够，
    # 补题真正撞的往往是库里没被抽中的那批。
    existing = []
    if args.avoid and os.path.exists(args.avoid):
        try:
            existing = json.load(io.open(args.avoid, encoding='utf-8'))
        except Exception:
            existing = []
    try:
        import bank_fix
        import tag_bank
        dead = bank_fix.load_drop()
        tags = tag_bank.load_tags()
        tagged = {k for k, v in tags.items() if theme in v}
        seen = {(x.get('stem') or '') for x in existing}
        n_same = 0
        for qid, stem, ans, _ in index:
            if qid in dead or stem in seen:
                continue
            if theme in stem or qid in tagged:
                existing.append({'stem': stem, 'ans': ans})
                seen.add(stem)
                n_same += 1
                # 30 条封顶：A 组最后只会取最相关的 14 条（point_dedup._pick_a），
                # 收 50 条只是多花时间读库，不增加判重质量。
                if n_same >= 30:
                    break
    except Exception:
        pass
    # 三题模板题不进考点去重：它们固定是「朝代/身份/称号」，库里本来就有同类题，
    # 交给模型判的话每期都会被当成重复删掉，1-3 号槽又空回去。
    _syn = [q for q in cands if q.get('synthetic')]
    _rest = [q for q in cands if not q.get('synthetic')]
    if _rest:
        # 模板题本身不参与判断（每期都是那三句，判了必被删），但要把它的题干
        # 放进 A 组当参照，否则普通题会和模板题撞——实测「最重要的身份」出过两遍。
        for q in _syn:
            existing.append({'stem': q['stem'], 'ans': q['opts']['ABCD'.index(q['ans'])]})
        print('\n[考点去重] 对照已选的 %d 道题…' % len(existing))
        try:
            import point_dedup
            drop_idx = point_dedup.prune(_rest, existing)
        except Exception as e:
            print('   跳过（%s）' % str(e)[:60])
            drop_idx = set()
        if drop_idx:
            # point_dedup 自带 STRICT 全灭复核，但实测抗战 4 道候选复核后
            # 仍被全部判重复（模型按「同主题就一刀切」）。这里再兜一道客观
            # 判据：答案是同一个具体事实的才丢，不同答案的一律保留。
            if len(_rest) > 1 and len(drop_idx) >= len(_rest):
                _keep, _seen_ans = set(), set()
                for i, q in enumerate(_rest, 1):
                    _a = dedup.norm(pick.ans_text(q))
                    if not _a or _a not in _seen_ans:
                        _keep.add(i)
                        if _a:
                            _seen_ans.add(_a)
                _before = len(drop_idx)
                drop_idx = {i for i in drop_idx if i not in _keep}
                print('   [去重] 首轮全灭，按答案兜底保留 %d 道（原判丢 %d 道）'
                      % (len(_keep), _before))
            for i in sorted(drop_idx):
                print('   X %s' % _rest[i - 1]['stem'][:42])
            _rest = [q for i, q in enumerate(_rest, 1) if i not in drop_idx]
            print('   丢掉 %d 道，剩 %d 道' % (len(drop_idx), len(_rest)))
        else:
            print('   没有重复')

        # 被删掉的名额要用剩下的知识点补回来。不补的话，库里越攒越多，
        # 补题能出的题就越少——用户会觉得「补了几次还是不够」。
        # 原来这里什么都不做，一轮 4 道候选删掉 3 道就只剩 1 道交出去。
        _lack = n_want - len(_rest)      # 要凑够 n_want 道普通题（模板题不算在里面）
        if drop_idx and _lack > 0:
            _used = {(q.get('point') or '') for q in cands}
            _spare = [p for p in _order if (p.get('point') or '') not in _used]
            print('   缺口 %d 道，从剩余 %d 个知识点里补' % (_lack, len(_spare)))
            _got = 0
            for p in _spare:
                if _got >= _lack:
                    break
                _bd = slot_diff(p, kind)
                if p.get('level') == 'C' and _bd == 0:
                    continue
                ptype = p.get('type') or '其他'
                if type_count.get(ptype, 0) >= cap_type + 1:
                    continue
                try:
                    # 主题模式没有维基原文，依据在 fact 里；补位这一段原来
                    # 只传 quote，fact 留空，check_question 一律判「事实陈述
                    # 太短，没法核对」，实测 14 道补位题里 13 道死在这里。
                    _src2 = (p.get('fact') if kind == 'topic' else p.get('quote'))
                    _src2 = _src2 or p.get('quote') or p.get('fact') or ''
                    q = ask(QUESTION_SYS,
                            ('主题：%s\n知识点：%s\n类型：%s\n原文依据：%s\n\n出题硬约束：\n%s\n'
                             '- 答案不能是「%s」本身'
                             % (theme, p.get('point'), ptype, _src2,
                                rules_block, theme)), 600)
                except Exception:
                    continue
                q['quote'] = p.get('quote') or p.get('fact') or ''
                q['fact'] = p.get('fact') or p.get('quote') or ''
                q['point'] = p.get('point')
                q['level'] = p.get('level')
                q['slot'] = p.get('slot')
                q['band'] = p.get('band')
                q['type'] = ptype
                q['stem'] = (q.get('stem') or '').strip()
                if q['stem'] and not q['stem'].endswith(('？', '?', '。', '！', '…')):
                    q['stem'] += '？'
                ok2, why2 = check_question(q, theme, text, rules_block, index,
                                           topic_mode=(kind == 'topic'), kind_hint=kind)
                print('   补. %-30s %s' % (q['stem'][:28], 'OK' if ok2 else 'X ' + why2))
                if not ok2:
                    continue
                # 补出来的这道还得再过一次考点去重，别再撞回去
                try:
                    if point_dedup.prune([q], _syn + _rest):
                        print('      （和已选的重复，不要）')
                        continue
                except Exception:
                    pass
                _rest.append(q)
                type_count[ptype] = type_count.get(ptype, 0) + 1
                _got += 1
            print('   补回 %d 道，共 %d 道' % (_got, len(_rest)))
    if _syn:
        print('   模板题 %d 道不参与去重，直接留' % len(_syn))
    cands = _syn + _rest

    # AI 默认把正确答案放第一位，不洗的话十道全选 A。轮转分配再打散，保证均衡。
    letters = 'ABCD'
    slots = [letters[i % 4] for i in range(len(cands))]
    random.shuffle(slots)
    for q, slot in zip(cands, slots):
        ans_text = q['opts'][letters.index(q['ans'])]
        others = [o for o in q['opts'] if o != ans_text]
        random.shuffle(others)
        pos = letters.index(slot)
        q['opts'] = others[:pos] + [ans_text] + others[pos:]
        q['ans'] = slot

    # 抽题侧 pick.dedupe_by_answer 只管「一期里」的答案重复，补题入库前
    # 也得挡一道：同批候选里答案相同，观众连着答就是在看重复题（实测
    # 「抗战胜利纪念日」两题答案都是 9 月 3 日）。按洗牌后的答案文本判，
    # 不按 A/B/C/D 字母——字母是随机的，文本才是那个事实。
    _seen_ans, _kept = set(), []
    for q in cands:
        _a = dedup.norm(pick.ans_text(q))
        if _a and _a in _seen_ans:
            print('   [答案去重] 丢掉：%s' % q['stem'][:36])
            continue
        if _a:
            _seen_ans.add(_a)
        _kept.append(q)
    if len(_kept) != len(cands):
        print('   答案去重：%d → %d 道' % (len(cands), len(_kept)))
        cands = _kept

    print('\n[3/3] 结果：%d 道可用，%d 道被筛掉' % (len(cands), len(fails)))
    from collections import Counter
    print('  答案分布：%s' % dict(sorted(Counter(q['ans'] for q in cands).items())))

    if not cands:
        print('一道都没过。看看筛掉的原因：')
        for pt, why in fails[:10]:
            print('  %-30s %s' % (str(pt)[:28], why))
        mark(phase='结束', ok=False, error='一道题都没通过校验（多半是踩规则或与库里重复）')
        return

    # 预览
    print('\n' + '=' * 66)
    for i, q in enumerate(cands, 1):
        print('%2d. %s' % (i, q['stem']))
        print('    %s' % ' / '.join('%s.%s' % ('ABCD'[j], o) for j, o in enumerate(q['opts'])))
        print('    答案 %s ｜ %s' % (q['ans'], q['expl']))
        print('    依据：%s' % q['quote'][:50])
    print('=' * 66)

    out = os.path.join(HERE, '_topic_candidates.json')
    json.dump(cands, io.open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('候选已存：%s' % out)

    added = 0
    if args.save:
        added = save_to_bank(theme, cands, kind)
    else:
        print('（没入库。看过后加 --save 再跑，或告诉我哪几道要）')
    mark(phase='结束', ok=True, added=added, saved=bool(args.save),
         error='', candidates=len(cands))


def save_to_bank(theme, cands, kind='person'):
    bank_file = os.path.join(HERE, 'topic-unified.json')
    bank = json.load(io.open(bank_file, encoding='utf-8')) if os.path.exists(bank_file) else []
    have = {x.get('id') for x in bank}
    # 只查 id 不够：每次入库 id 都是新时间戳，同一道题能反复进来
    have_stem = {(x.get('stem') or '').strip() for x in bank}
    stamp = time.strftime('%m%d%H%M')
    # 主题类（世界之最）既不是朝代也不是人物，单独标一类，抽题时才不会被
    # 当成「人物专题」去套二十格清单
    mod, topic = {'dynasty': ('朝代', '历史'),
                  'topic': ('主题', '常识'),
                  'subject': ('学科', '常识')}.get(kind, ('人物', '人物'))
    added = []
    # 题号带时间戳，但只到分钟。同一分钟里连点两次补题，第二批的 01~12
    # 会跟第一批完全撞号，被当成「已存在」全部跳过——用户看到的就是
    # 「补了两次，一道都没进来」（2026-12-04 实测，added=0）。
    # 这里撞号就往后顺延序号，保证同一分钟内两批题都能落库。
    _seq = 0
    for q in cands:
        _seq += 1
        qid = 'tp-%s-%02d' % (stamp, _seq)
        while qid in have:
            _seq += 1
            qid = 'tp-%s-%02d' % (stamp, _seq)
        if q['stem'].strip() in have_stem:
            continue
        # 解析太短的入库也抽不到（抽题侧要求 12 字以上），别留这种死数据
        if len((q.get('expl') or '').strip()) < 12:
            print('  入库跳过（解析只有 %d 字）：%s'
                  % (len((q.get('expl') or '').strip()), q['stem'][:20]))
            continue
        added.append({
            'id': qid, 'src': '%s专题' % theme, 'mod': mod, 'topic': topic,
            'stem': q['stem'],
            'opts': [{'k': 'ABCD'[j], 'v': o} for j, o in enumerate(q['opts'])],
            'ans': q['ans'], 'expl': q['expl'], 'neg': False,
            # 难度必须存下来：抽题时要靠它把最简单的三道排在最前
            'level': q.get('level') or '',
            # 清单编号：抽题时按它排开场顺序（庙号、称号这些在前）
            'slot': q.get('slot'),
            # 人物题按五层分档定难度：1-8 易、9-14 中、15-20 难。
            # 不按 level 走，是因为 15-20 也常被标 B，混在一起单调排序就乱了。
            'diff': (slot_diff(q, kind) if slot_diff(q, kind) is not None
                     else {'A': 0, 'B': 1, 'C': 2}.get(q.get('level'), 1)),
            'evidence': {'quote': q['quote'], 'source': '维基百科「%s」' % theme},
        })
    bank.extend(added)
    json.dump(bank, io.open(bank_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    tags_file = os.path.join(HERE, 'bank-tags.json')
    tags = json.load(io.open(tags_file, encoding='utf-8'))
    for x in added:
        tags[x['id']] = {theme: mod}
    json.dump(tags, io.open(tags_file, 'w', encoding='utf-8'), ensure_ascii=False)
    print('入库 %d 道 → topic-unified.json，标签已写（%s/%s）' % (len(added), mod, topic))
    return len(added)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        # 抓词条失败、JSON 解析炸了这类没走到 mark 的异常，也得留下原因
        mark(topic=sys.argv[1] if len(sys.argv) > 1 else '',
             phase='结束', ok=False, error=str(e)[:200])
        print('补题失败：', str(e)[:200])
