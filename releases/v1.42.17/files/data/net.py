# -*- coding: utf-8 -*-
"""统一出口网络：本机代理探测 + 带重试的抓取。

这台机器直连维基、raw.githubusercontent 都不通，但本地的科学上网客户端
在 127.0.0.1:7897 上开了 HTTP 代理。所有抓取都走这里，避免每个脚本各写一遍。
"""
import os
import json
import time
import urllib.request
import urllib.error

CANDIDATES = [7897, 7890, 7891, 10809, 1080, 8889, 2080]
_state = {'proxy': None, 'checked': False}


def detect(timeout=6):
    """探测可用代理，返回 'http://127.0.0.1:PORT' 或 None。"""
    if _state['checked']:
        return _state['proxy']

    env = os.environ.get('QUIZ_PROXY')
    if env:
        _state.update(proxy=env, checked=True)
        return env

    for port in CANDIDATES:
        p = 'http://127.0.0.1:%d' % port
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({'http': p, 'https': p}))
        try:
            req = urllib.request.Request('https://zh.wikipedia.org/w/api.php?action=query&format=json&titles=x',
                                         headers={'User-Agent': 'quiz-bot/1.0'})
            op.open(req, timeout=timeout).read()
            _state.update(proxy=p, checked=True)
            return p
        except Exception:
            continue

    _state.update(proxy=None, checked=True)
    return None


def opener():
    p = detect()
    if p:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({'http': p, 'https': p}))
    return urllib.request.build_opener()


def get(url, headers=None, timeout=40, retries=2):
    h = {'User-Agent': 'Mozilla/5.0 (quiz-bot)'}
    if headers:
        h.update(headers)
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=h)
            return opener().open(req, timeout=timeout).read()
        except urllib.error.HTTPError as e:
            last = e
            # 429 是维基的限流，得等久一点，别硬撞
            wait = 8 * (i + 1) if e.code == 429 else 1.5 * (i + 1)
            time.sleep(wait)
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


def get_json(url, headers=None, timeout=40):
    return json.loads(get(url, headers=headers, timeout=timeout).decode('utf-8', 'ignore'))


def sparql(query, timeout=90):
    """查维基数据。返回 bindings 列表。"""
    import urllib.parse
    url = 'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(query)
    d = get_json(url, headers={'Accept': 'application/sparql-results+json'}, timeout=timeout)
    return d['results']['bindings']


if __name__ == '__main__':
    p = detect()
    print('代理:', p or '未找到')
    if p:
        print('维基:', len(get('https://zh.wikipedia.org/w/api.php?action=query&format=json&titles=x')))
