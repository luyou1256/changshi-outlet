# -*- coding: utf-8 -*-
"""把「家国小百科」55 期视频文案（ASR 转写）拆成 题干 + 答案。

ASR 文本的毛病：一道题的答案常粘在下一道题前面（「万个三我国大约有多少个县」），
序号被念成「二十」混进正文，同音字满天飞（长庐盐厂／爱丁湖／瑟林错）。

所以不让正则硬拆——用模型拆。但模型会顺手改写甚至编造，因此要求它额外吐出
`raw`（答案在原文里的原样片段），再机械校验 raw 确实存在于原文；
对不上的单独列出来人工看，不混进题库。

另外两处机械修补（都从原文取值，不让模型自由发挥）：
- 模型爱把「……的省份是 海南省」里的「是」丢掉，题干读起来像陈述句。按原文里
  题干后面紧跟的那个连接字补回去。
- 题干末尾没有标点，补一个问号——pick.stem_ok 要求题干以标点收尾。
"""
import io
import os
import re
import sys
import json
import time
import glob
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = r'D:\Projects\家国小百科_视频文本'
OUT = os.path.join(HERE, 'jiaguo-raw.json')

SYS = '''任务：把抖音答题视频的语音识别文本拆成一道道题，输出 JSON 数组。
数组元素字段：q（题干）、a（答案）、raw（答案在原文中的原样连续片段）、topic（题材）。

规则：
1 只切分、删序号（第X题、一二三、二十），不要改写题干，不要补全句子，不要把口语改成书面语。
2 答案只留答案本身，去掉「正确答案」「答案是」和 a/b/c/d 选项字母；答案后面跟着的解释整句丢掉，不要写进 a。
3 同音错字要改对（长庐盐厂→长芦盐场、爱丁湖→艾丁湖、瑟林错→色林错、蟾渊→澶渊），只改字不改意思，拿不准就留原字。
4 不要输出的题：必须看图/轮廓/地图才能答的；原声漏念答案的；题干只剩半句的；同一问有多个并列正确答案的。
5 topic 取 地理（行政区划地形河流气候世界地理省份简称城市别称首都景观）、历史（近代史抗战党史古代史）、国情（国家制度宪法法律国旗国歌科技成就港澳台）、文化（二十四节气非遗传统节日诗词书画戏曲）。
6 raw 必须是原文里真实存在的一段字，用来核对答案，不能是改写后的答案。
7 题干保留答案前面那个「是/为/有」之类的连接字，不要把题干削成名词短语。

只输出 JSON 数组，不要任何说明。'''

# 题干后面紧跟这些字时，说明模型把连接词削掉了，补回题干
LINK = ('是', '为', '即', '有', '约', '大约', '叫做', '称为', '指的是')


def body_of(path):
    txt = io.open(path, encoding='utf-8').read()
    if '----------------------------------------' in txt:
        txt = txt.split('----------------------------------------', 1)[1]
    return txt.strip()


def norm(s):
    return re.sub(r'\s+', '', s or '')


def grams(s, k=6):
    s = norm(s)
    return {s[i:i + k] for i in range(max(0, len(s) - k + 1))}


def coverage(q, src):
    """题干有多少 6-gram 出现在原文里——用来抓模型自己重写过的题。"""
    g = grams(q)
    if not g:
        return 0.0
    return sum(1 for x in g if x in src) / len(g)


def ask(body, conf):
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': '语音识别原文：\n' + body}],
                         conf=conf, temperature=0.1, max_tokens=2500, timeout=260)
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:120])
    return json.loads(m.group(0))


def polish(q, src):
    """补回被削掉的连接字，再补问号。都从原文里取，不凭空加。"""
    qn = norm(q).rstrip('？?。：:')
    idx = src.find(qn)
    if idx >= 0:
        tail = src[idx + len(qn):]
        for w in sorted(LINK, key=len, reverse=True):
            if tail.startswith(w):
                qn += w
                break
    if not qn.endswith(('？', '?', '：', '。')):
        qn += '？'
    return qn


def work(fp, conf, out_dir):
    name = os.path.basename(fp)
    body = body_of(fp)
    src = norm(body)
    rows = None
    for attempt in range(4):
        try:
            rows = ask(body, conf)
            break
        except Exception as e:
            if attempt == 3:
                return name, None, str(e)[:80]
            time.sleep(4 * (attempt + 1))
    out = []
    for i, r in enumerate(rows, 1):
        q = (r.get('q') or '').strip()
        a = (r.get('a') or '').strip()
        raw = (r.get('raw') or '').strip()
        if not q or not a:
            continue
        # 答案开头残留的「是」去掉
        a = re.sub(r'^(是|为|约为|大约|即)', '', a).strip()
        out.append(dict(
            file=name[:2], no=i, q=polish(q, src), a=a, raw=raw,
            topic=(r.get('topic') or '').strip(), ok=1,
            ans_in_src=int(norm(raw) in src) if raw else 0,
            ans_guess_in_src=int(norm(a) in src),
            q_cov=round(coverage(q, src), 2),
        ))
    return name, out, None


def main():
    conf = ai_client.load()
    files = sorted(glob.glob(os.path.join(SRC, '[0-9][0-9]_*.txt')))
    print('共 %d 个文案文件' % len(files), flush=True)

    lock = threading.Lock()
    results = {}

    def run(fp):
        name, rows, err = work(fp, conf, None)
        with lock:
            if rows is None:
                print('  [失败] %s %s' % (name, err), flush=True)
                return
            results[name] = rows
            print('  %-30s → %2d 题' % (name[:30], len(rows)), flush=True)

    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(run, files))

    rows = []
    for k in sorted(results):
        rows += results[k]
    json.dump(rows, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    bad_raw = [r for r in rows if not r['ans_in_src'] and not r['ans_guess_in_src']]
    low_q = [r for r in rows if r['q_cov'] < 0.5]
    print('\n拆出 %d 题；答案对不上原文 %d 条，题干疑似重写 %d 条' %
          (len(rows), len(bad_raw), len(low_q)), flush=True)
    for r in bad_raw[:20]:
        print('   [%s-%d] %s → %s（raw「%s」）' % (r['file'], r['no'], r['q'][:26], r['a'], r['raw']), flush=True)
    for r in low_q[:20]:
        print('   [%s-%d] cov=%.2f %s' % (r['file'], r['no'], r['q_cov'], r['q'][:34]), flush=True)


if __name__ == '__main__':
    main()
