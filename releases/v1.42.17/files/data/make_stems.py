# -*- coding: utf-8 -*-
"""补题专用链路（2026-12-03）：先列题干+答案 -> 查重 -> 补干扰项 -> 入库。

跟正常的 make_topic.py 是两条路：
  - make_topic.py  : 抓资料 -> 提知识点 -> 每个知识点现出一道完整四选一
  - make_stems.py  : AI 一次列题干+答案 -> 三层查重 -> ai_options 补干扰项

为什么要拆出来：正常出题保留原样；只有「题不够自动补题」才走这条——
先把不重复的题干挑出来，再花钱给它们配选项，避免给重复题白补干扰项。

用法：
    python make_stems.py 抗日战争 --n 6 --save --avoid _avoid.json
    python make_stems.py 世界之最 --n 8 --save --bands easy
"""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ai_client
import ai_options
import dedup
import make_topic
import pick
import point_dedup
from make_topic import mark

STEM_SYS = '''你是中文快问快答题的命题编辑。围绕一个主题，列出若干道快问快答题的题干和正确答案。

只输出 JSON 数组，每题一项，不要任何解释文字：
[{"stem":"题干？","ans":"正确答案文本","fact":"一句事实依据","level":"B"}]

字段硬要求：
- stem：一句话，15-25 字，像快问快答的口吻，不要「下列哪一项」这种试卷腔，句末带问号。
- ans：正确答案的**具体文本**（如「9月3日」「卢沟桥事变」「青藏高原」），
  2-8 个字。不要写 A/B/C/D，不要写「以上都对」「不知道」，不要解释。
- fact：一句能核对的事实依据，写清名称+数字或具体事实（至少 8 个字），
  供后面的审核用。
- level：难度，A=简单（大众常识）、B=中等、C=较难（冷一点但课本层次）。

出题硬底线：
1. 答案唯一、确定、无争议。不许出现「大约/左右/可能/大概/差不多」。
2. 答案不能就是主题词本身（送分题）。
3. 不问专门研究者才答得出的细节（具体法令条款、某著作第几卷、某学者具体评价）。
4. 不要问「死」字相关，要表达就用「享年」「去世」「终老」。
5. 不要写「另有一说」「有观点认为」「一般认为」——答案就是确定的。
6. 【已经出过的考点，一条都不许再出】这些题观众已经在往期或本期答过了，
   换个全新事实再出；「最X的Y」里只要 Y 被用过，就别再出同一个 Y。
'''


def ask_stems(theme, n, avoid_stems, bands, keywords):
    """一次调用列出 n 道题的题干+答案，返回原始列表。"""
    conf = dict(ai_client.load())
    conf['model'] = 'deepseek-chat'   # flash 会把预算全花在思考上、正文交白卷

    u = '主题：%s\n请列出 %d 道快问快答题。\n' % (theme, n)
    if keywords:
        u += '\n本轮围绕这些关键词出题（每个至少一道）：%s\n' % '、'.join(keywords)
    if bands:
        _lv = {'easy': 'A', 'mid': 'B', 'hard': 'C'}
        u += '\n本轮只出 %s 档（level 只写 %s）。\n' % (
            '/'.join(bands), '/'.join(_lv.get(b, b) for b in bands))
    if avoid_stems:
        # 往期 + 本期已经出过的题，全交给模型避开。上限 40 条：
        # 再多会把输出预算挤没，而且模型看不过来照样撞。
        u += '\n【已经出过的题，考点一条都不许重复】\n'
        u += '\n'.join('- ' + s for s in avoid_stems[:40])
        u += '\n'

    txt = ai_client.chat(
        [{'role': 'system', 'content': STEM_SYS}, {'role': 'user', 'content': u}],
        # 一次列 20 道，题干+答案+事实+难度大约 4600 token；3000 会把尾部
        # 截断成半句 JSON，整批解析失败。按题数给预算，上限 6000。
        conf=conf, temperature=0.3, max_tokens=min(6000, 1000 + 180 * n),
        thinking=False, timeout=180,
        tag='列题干答案')
    data = make_topic.parse_json(txt)
    if isinstance(data, dict):
        data = data.get('items') or data.get('questions') or data.get('stems') or []
    return [x for x in data if isinstance(x, dict)]


def ans_text(x):
    """答案文本。题库里 opts 是 [{'k','v'}]，pick.ans_text 只认字符串列表，
    直接传字典进去会把整个 {'k','v'} 当答案——这里自己取 v。"""
    a = x.get('ans') or ''
    opts = x.get('opts') or []
    if a in 'ABCD' and len(opts) == 4:
        o = opts['ABCD'.index(a)]
        return (o.get('v') if isinstance(o, dict) else str(o)).strip()
    return str(a).strip()


def build_avoid(theme, args):
    """往期（历史 + 题库同主题）+ 本期（--avoid）的题干和答案，用于查重。"""
    out = []

    def add(stem, ans=''):
        s = (stem or '').strip()
        if not isinstance(ans, str):
            ans = str(ans)
        if s and s not in {x['stem'] for x in out}:
            out.append({'stem': s, 'ans': (ans or '').strip()})

    # 语义去重的判据是「答案是不是同一个事实」。往期只给题干、不给答案，
    # 模型就只能按题材一刀切——实测把「担任什么官职」判成和「扇子什么材料」
    # 重复。这里从题库和历史里把答案文本补回去。
    ans_by_stem = {}
    try:
        for x in dedup.load_bank():
            if x.get('stem'):
                ans_by_stem[x['stem'].strip()] = ans_text(x)
    except Exception:
        pass
    try:
        eps = json.load(io.open(os.path.join(HERE, 'history.json'),
                                encoding='utf-8')).get('episodes') or []
        for e in eps:
            if theme in (e.get('topic') or ''):
                for it in (e.get('items') or []):
                    if it.get('stem'):
                        ans_by_stem[it['stem'].strip()] = ans_text(it)
    except Exception:
        pass

    for s in make_topic.prior_questions(theme, 40):
        add(s, ans_by_stem.get(s.strip(), ''))
    if args.avoid and os.path.exists(args.avoid):
        try:
            for x in json.load(io.open(args.avoid, encoding='utf-8')):
                if isinstance(x, dict):
                    add(x.get('stem'),
                        ans_text(x) or ans_by_stem.get((x.get('stem') or '').strip(), ''))
        except Exception as e:
            print('  avoid 读取失败：%s' % str(e)[:60])
    return out


def dedupe_stems(theme, rows, existing, index):
    """查重三层：字面 -> 答案文本 -> 语义（往期+本期都在 A 组）。"""
    kept, n_lit, n_ans = [], 0, 0
    seen_ans = set()
    for r in rows:
        st = (r.get('stem') or '').strip()
        ans = (r.get('ans') or '').strip()
        if len(st) < 8 or len(st) > pick.MAX_STEM or not ans or len(ans) > 10:
            continue
        # 字面查重：题干相同就是同一道题（判据不挂答案）
        hit = dedup.find(index, st, limit=1)
        if hit and hit[0][3] >= 0.72:
            n_lit += 1
            continue
        # 答案相同：观众连着答两个同一个事实就是重复
        a = dedup.norm(ans)
        if a in seen_ans:
            n_ans += 1
            continue
        if a:
            seen_ans.add(a)
        r['stem'] = st
        r['ans'] = ans
        kept.append(r)
    print('  查重：字面丢 %d 道、答案重复丢 %d 道，剩 %d 道' % (n_lit, n_ans, len(kept)))

    if kept and existing:
        try:
            drop = point_dedup.prune(kept, existing)
        except Exception as e:
            print('  语义去重跳过（%s）' % str(e)[:60])
            drop = set()
        if drop:
            print('  语义去重丢 %d 道' % len(drop))
            # 全灭兜底：答案是不同具体事实的一律保留（同 make_topic 的口径）
            if len(kept) > 1 and len(drop) >= len(kept):
                _keep, _seen = set(), set()
                for i, q in enumerate(kept, 1):
                    a = dedup.norm(q.get('ans') or '')
                    if not a or a not in _seen:
                        _keep.add(i)
                        if a:
                            _seen.add(a)
                print('  [去重] 首轮全灭，按答案兜底保留 %d 道' % len(_keep))
                drop = {i for i in drop if i not in _keep}
            for i in sorted(drop):
                if 1 <= i <= len(kept):
                    print('    X %s（答案 %s）' % (kept[i - 1]['stem'][:36],
                                                 kept[i - 1].get('ans', '')))
            kept = [q for i, q in enumerate(kept, 1) if i not in drop]
    return kept


def fill_options(rows):
    """用现成的 ai_options 给「题干+答案」补三个干扰项和一句解析。"""
    conf = dict(ai_client.load())
    conf['model'] = 'deepseek-chat'

    def work(r):
        for attempt in range(2):
            try:
                opts, expl = ai_options.ask(r, conf)
            except Exception:
                continue
            fake = {'ans': r['ans']}
            if not ai_options.valid(fake, opts, expl):
                continue
            # ai_options 允许最长的选项比答案多 8 字（最多 20 字），
            # 但抽题侧 pick.MAX_OPT=10，超了入库也抽不到——这里直接卡死。
            if max(len(o) for o in opts) > pick.MAX_OPT:
                continue
            if make_topic.alias_conflict(opts + [r['ans']]):
                continue
            four = list(opts) + [r['ans']]
            random.shuffle(four)
            r['opts'] = four
            r['ans_letter'] = 'ABCD'[four.index(r['ans'])]
            r['expl'] = expl.strip()
            return True
        return False

    with ThreadPoolExecutor(max_workers=4) as ex:
        ok = list(ex.map(work, rows))
    kept = [r for r, good in zip(rows, ok) if good]
    print('  补干扰项：%d/%d 道通过' % (len(kept), len(rows)))
    return kept


def to_bank_candidates(rows, theme, kind):
    out = []
    for r in rows:
        lv = (r.get('level') or 'B').strip().upper()
        if lv not in ('A', 'B', 'C'):
            lv = 'B'
        out.append({
            'stem': r['stem'],
            'opts': r['opts'],
            'ans': r['ans_letter'],
            'expl': r['expl'],
            'quote': r.get('fact') or '',
            'fact': r.get('fact') or '',
            'level': lv,
            'band': {'A': 'easy', 'B': 'mid', 'C': 'hard'}[lv],
            'slot': None,
            'type': r.get('type') or '人文',
            'point': r['stem'],
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('topic')
    ap.add_argument('--n', type=int, default=20, help='一次列几道（默认 20）')
    ap.add_argument('--points', type=int, default=0, help='一次列几道（默认等于 --n）')
    ap.add_argument('--save', action='store_true', help='入库并打标签')
    ap.add_argument('--avoid', default='', help='本期已出题的 JSON 文件')
    ap.add_argument('--bands', default='', help='只补这几档：easy,mid,hard')
    ap.add_argument('--keywords', default='', help='围绕这些关键词补题')
    args = ap.parse_args()

    theme = args.topic.strip()
    bands = [b for b in (args.bands or '').split(',') if b in make_topic.BAND_DIFF]
    keywords = [k.strip() for k in (args.keywords or '').split(',') if k.strip()]
    # 服务端固定传 --n 20；--points 只留作手动调量的口子。缺口多大都列 20 道，
    # 查重后剩下的全部入库，不按缺口截断——多出来的题留着下期用。
    n_want = args.n
    n_list = args.points or n_want
    kind = make_topic.classify_theme(theme)

    mark(topic=theme, phase='开始', ok=False, added=0, error='')
    print('补题（新链路）：%s，目标 %d 道，一次列 %d 道' % (theme, n_want, n_list))

    if not ai_client.ready():
        msg = '还没配 API Key'
        print(msg)
        mark(phase='结束', ok=False, error=msg)
        return

    mark(phase='列题干答案')
    print('[1/3] 列题干+答案…')
    existing = build_avoid(theme, args)
    print('  往期+本期参照 %d 道' % len(existing))
    try:
        rows = ask_stems(theme, n_list, [x['stem'] for x in existing], bands, keywords)
    except Exception as e:
        msg = '列题干失败：%s' % str(e)[:120]
        print(msg)
        mark(phase='结束', ok=False, error=msg)
        return
    print('  列出 %d 道' % len(rows))

    if bands:
        _want = {make_topic.BAND_DIFF[b] for b in bands}
        rows = [r for r in rows
                if ({'A': 0, 'B': 1, 'C': 2}.get(
                    (r.get('level') or '').strip().upper(), 1) in _want)]
        print('  按档位筛后 %d 道' % len(rows))

    mark(phase='查重')
    print('[2/3] 查重（往期+本期）…')
    index = dedup.build_index(dedup.load_bank())
    rows = dedupe_stems(theme, rows, existing, index)
    # 不再截断到缺口数：一次列 20 道，查重后能用的全部入库

    mark(phase='补干扰项')
    print('[3/3] 补干扰项…')
    rows = fill_options(rows)

    cands = to_bank_candidates(rows, theme, kind)
    # 同批答案再挡一道（补选项期间没变，但 ai_options 可能改过 ans 字段）
    _seen, _keep = set(), []
    for q in cands:
        a = dedup.norm(ans_text(q))
        if a and a in _seen:
            continue
        if a:
            _seen.add(a)
        _keep.append(q)
    cands = _keep

    print('\n结果：%d 道可用' % len(cands))
    for i, q in enumerate(cands, 1):
        print('%2d. %s' % (i, q['stem']))
        print('    %s' % ' / '.join('%s.%s' % ('ABCD'[j], o)
                                   for j, o in enumerate(q['opts'])))
        print('    答案 %s ｜ %s' % (q['ans'], q['expl']))

    out = os.path.join(HERE, '_topic_candidates.json')
    json.dump(cands, io.open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('候选已存：%s' % out)

    added = 0
    if args.save and cands:
        added = make_topic.save_to_bank(theme, cands, kind)
    elif args.save:
        print('0 道可用，没入库')

    mark(phase='结束', ok=bool(cands), added=added, saved=bool(args.save),
         error='' if cands else '一道题都没通过查重和补选项')
    if not cands:
        print('没有可用题。多半是列的考点全撞库，换个主题或关键词再试。')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        mark(topic=sys.argv[1] if len(sys.argv) > 1 else '',
             phase='结束', ok=False, error=str(e)[:200])
        print('补题失败：%s' % str(e)[:200])
