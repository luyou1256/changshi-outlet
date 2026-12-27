# -*- coding: utf-8 -*-
"""看看模型调用花了多少 token。

用法：
    python ai_cost.py            今天
    python ai_cost.py 2026-11-23 指定日期
    python ai_cost.py all        全部

数据来自 ai_client 每次调用追加的 ai-usage.jsonl（只从 2026-11-23 开始有）。
费用按 ai-config.json 里的 price_in / price_out 折算（元/百万 token），没配就只报 token。
"""
import os, io, sys, json, collections

HERE = os.path.dirname(os.path.abspath(__file__))
USAGE = os.path.join(HERE, 'ai-usage.jsonl')
CONF = os.path.join(HERE, 'ai-config.json')


def price():
    try:
        c = json.load(io.open(CONF, encoding='utf-8'))
        return float(c.get('price_in') or 0), float(c.get('price_out') or 0)
    except Exception:
        return 0.0, 0.0


def main():
    arg = (sys.argv[1] if len(sys.argv) > 1 else 'today').strip()
    if not os.path.exists(USAGE):
        print('还没有调用记录（ai-usage.jsonl 不存在）。')
        return
    rows = []
    for line in io.open(USAGE, encoding='utf-8'):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    if arg not in ('all', '*'):
        day = arg if arg != 'today' else __import__('time').strftime('%Y-%m-%d')
        rows = [r for r in rows if r.get('ts', '').startswith(day)]
    if not rows:
        print('这段时间没有调用记录。')
        return

    pi, po = price()
    by_day = collections.defaultdict(lambda: [0, 0, 0, 0])
    by_tag = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        for bucket, key in ((by_day, r.get('ts', '')[:10]), (by_tag, r.get('tag') or '(未标)')):
            b = bucket[key]
            b[0] += 1
            b[1] += r.get('prompt', 0)
            b[2] += r.get('completion', 0)
            b[3] += r.get('reasoning', 0)

    def money(tin, tout):
        return tin / 1e6 * pi + tout / 1e6 * po if (pi or po) else 0.0

    def table(title, data):
        print(title)
        print('  %-14s %6s %10s %10s %8s %8s' % ('', '调用', '输入', '输出', '思考', '元'))
        tin = tout = tre = 0
        for k in sorted(data):
            n, a, b, c = data[k]
            tin += a
            tout += b
            tre += c
            cost = money(a, b)
            print('  %-14s %6d %10s %10s %8s %8s' % (
                k, n, format(a, ','), format(b, ','), format(c, ','),
                ('%.2f' % cost) if cost else '-'))
        print('  %-14s %6d %10s %10s %8s %8s' % (
            '合计', sum(v[0] for v in data.values()), format(tin, ','), format(tout, ','),
            format(tre, ','), ('%.2f' % money(tin, tout)) if (pi or po) else '-'))
        if tout:
            print('  思考占输出 %.0f%%' % (100.0 * tre / tout))
        print()

    table('按天：', by_day)
    if len(by_tag) > 1:
        table('按环节：', by_tag)
    if not (pi or po):
        print('提示：ai-config.json 里配 price_in / price_out（元/百万 token）就能直接算钱。')


if __name__ == '__main__':
    main()
