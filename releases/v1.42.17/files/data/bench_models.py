# -*- coding: utf-8 -*-
"""同一批真实素材，把几个模型拉出来跑一遍，比耗时、token、产出质量。

三类活对应流水线里最常跑的三件事：
  造干扰项（批量，最费 token）、审题（判断类）、打标签（批量，输出短）
全部关思考——这几个活本来就不需要长推理，开着比的是思考长度，没意义。
"""
import json
import io
import re
import time
import urllib.request

import ai_client
import ai_opts_huizong as O
import tag_bank as T

MODELS = ['qwen3.8-flash', 'qwen3.8-max', 'qwen4-max', 'deepseek-v4.1-flash',
          'qwen3.8-2.4t-a95b']
# 这个模型只收 enable_thinking=True，别的都会 400
THINK_ONLY = {'qwen3.8-2.4t-a95b'}

AUDIT_SYS = '''你是题库审校员。逐题检查：题干是否完整、标注答案是否正确、干扰项里有没有另一个也成立的。
只输出 JSON 数组，没有问题的题不要出现在数组里：
[{"i":2,"bad":"wrong_answer","why":"一句话理由"}]
bad 取值：bad_stem / wrong_answer / weak_option'''


def call(model, msgs, mt=900, timeout=200):
    conf = ai_client.load()
    body = {'model': model, 'messages': msgs, 'temperature': 0.3, 'max_tokens': mt}
    if model not in THINK_ONLY:
        body['enable_thinking'] = False
    req = urllib.request.Request(conf['base_url'].rstrip('/') + '/chat/completions',
                                 data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'Authorization': 'Bearer ' + conf['api_key']})
    t = time.time()
    d = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
    u = d.get('usage', {})
    return (d['choices'][0]['message'].get('content', ''), time.time() - t,
            u.get('prompt_tokens', 0), u.get('completion_tokens', 0))


def json_of(txt, kind):
    m = re.search(r'\[[\s\S]*\]' if kind == 'arr' else r'\{[\s\S]*\}', txt)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def task_opts(model, items):
    """造干扰项：有效率达到合格标准的题数就是质量分。"""
    user = '\n'.join('%d. %s\n   正确答案：%s\n   原解析：%s'
                     % (i, q['stem'], q['ans'], (q['expl'] or '')[:120])
                     for i, q in enumerate(items, 1))
    txt, el, pin, pout = call(model, [{'role': 'system', 'content': O.SYS},
                                      {'role': 'user', 'content': user}], 900)
    rows = json_of(txt, 'arr')
    ok = 0
    if rows:
        for r in rows:
            try:
                if int(r.get('i') or 0) < 1:
                    continue
                q = items[int(r['i']) - 1]
                if O.valid(q['ans'], [str(x).strip() for x in (r.get('opts') or [])],
                           str(r.get('expl') or '')):
                    ok += 1
            except Exception:
                pass
    return el, pin, pout, '%d/%d 合格' % (ok, len(items))


def task_audit(model, items):
    user = '\n'.join('%d. %s\n   选项：%s\n   标注答案：%s'
                     % (i, q['stem'], ' / '.join(o.get('v', '') if isinstance(o, dict) else str(o)
                                                 for o in (q.get('opts') or [])), q['ans'])
                     for i, q in enumerate(items, 1))
    txt, el, pin, pout = call(model, [{'role': 'system', 'content': AUDIT_SYS},
                                      {'role': 'user', 'content': user}], 600)
    rows = json_of(txt, 'arr')
    if rows is None:
        return el, pin, pout, 'JSON 无效'
    return el, pin, pout, '%d 道被标' % len(rows)


def task_tag(model, items):
    user = '\n'.join('%d. %s' % (i, q['stem']) for i, q in enumerate(items, 1))
    txt, el, pin, pout = call(model, [{'role': 'system', 'content': T.SYS},
                                      {'role': 'user', 'content': user}], 700)
    rows = json_of(txt, 'arr')
    if not rows:
        return el, pin, pout, 'JSON 无效'
    n = sum(len(r.get('e') or {}) for r in rows if isinstance(r, dict))
    return el, pin, pout, '%d 个标签' % n


def main():
    bank = json.load(io.open('huizong-bank.json', encoding='utf-8'))
    tagitems = json.load(io.open('huizong-bank.json', encoding='utf-8'))[200:215]
    opt_items = bank[:6]
    # 审题必须用带选项的题（huizong-bank 是补选项之前的原始库，没有 opts 字段）
    audit_items = json.load(io.open('huizong-unified.json', encoding='utf-8'))[:8]

    print('%-22s %-28s %-26s %-24s' % ('模型', '造干扰项(6道)', '审题(8道)', '打标签(15道)'))
    for m in MODELS:
        cells = []
        for fn, items in ((task_opts, opt_items), (task_audit, audit_items), (task_tag, tagitems)):
            try:
                el, pin, pout, q = fn(m, items)
                cells.append('%4.1fs 出%-4d %s' % (el, pout, q))
            except Exception as e:
                cells.append('ERR %s' % str(e)[:30])
        print('%-22s %-28s %-26s %-24s' % (m, cells[0], cells[1], cells[2]), flush=True)


if __name__ == '__main__':
    main()
