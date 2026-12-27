# -*- coding: utf-8 -*-
"""纯题干判重。

为什么不比答案：题干一样就是同一道题。旧脚本 import_huizong.same() 要求答案
也一致才算重复，于是「题干相同、答案写错」的会被当成两道题都收下，库里躺着
同一道题的两个矛盾答案，抽到哪条看运气。这里只比题干，答案冲突由调用方另判。
"""

from __future__ import annotations

import difflib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

JAC = 0.66      # bigram 重合度
SEQ = 0.62      # 序列相似度兜底

_PUNCT = set('，。？！、；：（）()《》〈〉【】[]·…—-_/\\| \t\n\r　"\'\u201c\u201d\u2018\u2019')


def norm(s: str) -> str:
    """归一化：去掉标点空白，全角转半角。只用于比对，不改原题。"""
    s = (s or '').strip()
    s = s.translate(str.maketrans(
        '０１２３４５６７８９ＡＢＣＤａｂｃｄ', '0123456789ABCDabcd'))
    return ''.join(ch for ch in s if ch not in _PUNCT)


def bigrams(s: str) -> set:
    t = norm(s)
    return {t[i:i + 2] for i in range(max(0, len(t) - 1))}


def same_stem(a: str, b: str, jac: float = JAC, seq: float = SEQ) -> bool:
    """两道题是不是同一个题干。"""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # 长度差太多直接否，省掉后面两次计算
    if min(len(na), len(nb)) / max(len(na), len(nb)) < 0.55:
        return False
    x, y = bigrams(a), bigrams(b)
    if x and y and len(x & y) / len(x | y) >= jac:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= seq


def build_index(items):
    """题库预处理成 [(id, stem, ans, 答案归一, bigrams)]，只做一次。"""
    out = []
    for it in items:
        st = it.get('stem') or ''
        if not st:
            continue
        out.append((it.get('id', ''), st, it.get('ans', ''), bigrams(st)))
    return out


def find(index, stem, limit: int = 5):
    """在索引里找重复。返回 [(id, 库里的stem, 库里答案, 相似度)]，按相似度降序。

    先比 bigram（快），候选再算序列相似度（准）。
    """
    target = bigrams(stem)
    if not target:
        return []
    cand = []
    for qid, qstem, qans, qbg in index:
        if not qbg:
            continue
        inter = len(target & qbg)
        jac = inter / len(target | qbg)
        if jac >= JAC * 0.85:
            cand.append((jac, qid, qstem, qans))
    if not cand:
        return []
    cand.sort(key=lambda x: -x[0])
    out = []
    for jac, qid, qstem, qans in cand[:limit]:
        seq = difflib.SequenceMatcher(None, norm(stem), norm(qstem)).ratio()
        out.append((qid, qstem, qans, max(jac, seq)))
    out.sort(key=lambda x: -x[3])
    return out


def load_bank(extra=()):
    """把库里所有题读进来。

    新加的专题题库文件别忘了往这里补——漏一个的后果是：补题时看不见之前生成过的题，
    每补一次就把同一批知识点重新生成一遍。实测李世民被生成了两遍，8 道题互相撞车。
    """
    files = ['unified.json', 'judge-bank.json', 'mh-unified.json', 'song-unified.json',
             'poem-unified.json', 'facts-unified.json', 'classics-unified.json',
             'k12-unified.json', 'jiaguo-unified.json', 'huizong-unified.json',
             'rescue-unified.json', 'douyin-unified.json',
             'libai-unified.json', 'topic-unified.json'] + list(extra)
    items = []
    for f in files:
        p = os.path.join(HERE, f)
        if not os.path.exists(p):
            continue
        try:
            items.extend(json.load(open(p, encoding='utf-8')))
        except Exception:
            pass
    return items
