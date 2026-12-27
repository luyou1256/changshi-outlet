# -*- coding: utf-8 -*-
"""用大模型把题库解析改写成一两句人话，结果写回 expl_ai 字段。

用法（OpenAI 兼容接口，DeepSeek / 通义 / 智谱 都行）：
    set OPENAI_API_KEY=sk-xxx
    set OPENAI_BASE_URL=https://api.deepseek.com/v1
    set AI_MODEL=deepseek-chat
    python ai_expl.py --limit 20          # 先跑 20 条看效果
    python ai_expl.py                     # 全量（断点续跑）

不传 key 时会提示，不会动题库。
"""
import os, io, json, re, sys, time, hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'expl_cache.json')
FILES = ['unified.json', 'judge-bank.json']

API_KEY = os.environ.get('OPENAI_API_KEY', '').strip()
BASE_URL = os.environ.get('OPENAI_BASE_URL', 'https://api.deepseek.com/v1').rstrip('/')
MODEL = os.environ.get('AI_MODEL', 'deepseek-chat')
WORKERS = int(os.environ.get('AI_WORKERS', '8'))

BAN = ['本题考查', '故本题', '因此选', '综上', '根据规定', '由题意']

SYS = ('你是公考常识题库的资深编辑。把官方解析改写成一句 18-30 字的大白话，'
       '讲清楚为什么是这个答案。硬性要求：'
       '1) 不复述题干；2) 不用「本题考查」「根据规定」「故答案」这类套话；'
       '3) 一句话讲完，句号结尾；4) 不得添加原文没有的事实；'
       '5) 只输出这句话本身，不要任何解释或引号。')


def need_ai(x):
    ai = (x.get('expl_ai') or '').strip()
    if ai:
        return False
    e = (x.get('expl') or '').strip()
    return len(e) > 34 or len(e) < 8      # 太长或太短都值得重写


def make_prompt(x):
    opts = x.get('opts') or x.get('options') or []
    if opts and isinstance(opts[0], dict):
        opts = [o['v'] for o in opts]
    lines = ['题干：' + re.sub(r'<[^>]+>', '', x['stem']),
             '选项：' + ' / '.join('%s. %s' % ('ABCD'[i], v) for i, v in enumerate(opts)) if opts else '',
             '正确答案：' + x['ans'],
             '官方解析：' + re.sub(r'<[^>]+>', '', (x.get('expl') or ''))[:300]]
    return '\n'.join([l for l in lines if l])


def call_llm(prompt):
    import urllib.request
    body = json.dumps({
        'model': MODEL,
        'messages': [{'role': 'system', 'content': SYS},
                     {'role': 'user', 'content': prompt}],
        'temperature': 0.3,
        'max_tokens': 120,
    }).encode('utf-8')
    req = urllib.request.Request(
        BASE_URL + '/chat/completions', data=body,
        headers={'Content-Type': 'application/json',
                 'Authorization': 'Bearer ' + API_KEY})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.loads(r.read().decode('utf-8'))
    return d['choices'][0]['message']['content'].strip()


def clean_out(s):
    s = s.strip().strip('"“”\'').strip()
    s = re.sub(r'^(改写|解析|答案)[:：]\s*', '', s)
    s = s.split('\n')[0].strip()
    return s


def valid(s):
    if not (12 <= len(s) <= 46):
        return False
    if any(b in s for b in BAN):
        return False
    return True


def main():
    limit = None
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])

    if not API_KEY:
        print('没检测到 OPENAI_API_KEY。')
        print('先设置再跑，例如：')
        print('  set OPENAI_API_KEY=sk-xxxx')
        print('  set OPENAI_BASE_URL=https://api.deepseek.com/v1')
        print('  set AI_MODEL=deepseek-chat')
        print('  python ai_expl.py --limit 20')
        sys.exit(2)

    cache = json.load(io.open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else {}
    todo, data = [], {}
    for fn in FILES:
        path = os.path.join(HERE, fn)
        if not os.path.exists(path):
            continue
        items = json.load(io.open(path, encoding='utf-8'))
        data[fn] = items
        for x in items:
            if need_ai(x) and x['id'] not in cache:
                todo.append((fn, x['id'], x))
    if limit:
        todo = todo[:limit]
    print('待改写 %d 条（已有缓存 %d 条）' % (len(todo), len(cache)))
    if not todo:
        return

    done = fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(call_llm, make_prompt(x)): (fn, xid) for fn, xid, x in todo}
        for f in as_completed(futs):
            fn, xid = futs[f]
            try:
                out = clean_out(f.result())
                if valid(out):
                    cache[xid] = out
                    done += 1
                else:
                    fail += 1
            except Exception as e:
                fail += 1
            if (done + fail) % 20 == 0:
                print('  进度 %d/%d  成功 %d 失败 %d  %.0fs'
                      % (done + fail, len(todo), done, fail, time.time() - t0))

    # 写回题库
    for fn, items in data.items():
        for x in items:
            if x['id'] in cache:
                x['expl_ai'] = cache[x['id']]
        json.dump(items, io.open(os.path.join(HERE, fn), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
    json.dump(cache, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('完成：成功 %d，失败 %d，用时 %.0fs' % (done, fail, time.time() - t0))
    print('缓存已写到', CACHE, '（中断了直接重跑会接着干）')
    if fail:
        print('失败的题会用规则压缩兜底，不影响出片。')


if __name__ == '__main__':
    main()
