# -*- coding: utf-8 -*-
"""模型配置与调用：任何 OpenAI 兼容接口都能用（DeepSeek / 通义 / 智谱 / OpenAI）。"""
import os, io, json, time, socket, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, 'ai-config.json')
USAGE = os.path.join(HERE, 'ai-usage.jsonl')

DEFAULTS = {
    'base_url': 'https://api.deepseek.com/v1',
    # 2026-12-06 实测：官方 api.deepseek.com 上没有 deepseek-flash 这个型号，
    # 调用只返回空字符串；能用的是 deepseek-chat。原来这里写「deepseek-chat
    # 已下线」是错的，照那个填会让文案生成直接失败。
    'model': 'deepseek-chat',
    'api_key': '',
    # 强模型：只给「审题、争议判断」这类需要真判断的活。留空就全走上面那个。
    # 三个字段可以只填模型名，地址和 Key 跟上面共用（同一个网关就是这种情况）
    'hard_model': '',
    'hard_base_url': '',
    'hard_api_key': '',
    # 配音（TTS）：和对话接口是两套东西，所以单独一组字段。
    # engine 留空或 edge 就走 edge-tts（免费但要联网）；填 qwen 走阿里百炼。
    'tts_engine': 'edge',
    'tts_base_url': 'https://dashscope.aliyuncs.com/api/v1',
    'tts_model': 'qwen3-tts-flash',
    'tts_api_key': '',
    'tts_voice': 'Neil',          # 千问音色，默认阿闻（新闻主持）
    'edge_voice': 'zh-CN-XiaoxiaoNeural',   # edge 音色，两个引擎各存各的
}


def load():
    conf = dict(DEFAULTS)
    if os.path.exists(CONF):
        try:
            conf.update(json.load(io.open(CONF, encoding='utf-8')))
        except Exception:
            pass
    # 环境变量优先，方便命令行跑
    conf['api_key'] = os.environ.get('OPENAI_API_KEY') or conf.get('api_key', '')
    conf['base_url'] = os.environ.get('OPENAI_BASE_URL') or conf.get('base_url', '')
    conf['model'] = os.environ.get('AI_MODEL') or conf.get('model', '')
    return conf


def save(conf):
    keep = {k: conf.get(k, '') for k in ('base_url', 'model', 'api_key',
                                         'hard_model', 'hard_base_url', 'hard_api_key',
                                         'tts_engine', 'tts_base_url', 'tts_model',
                                         'tts_api_key', 'tts_voice', 'edge_voice')}
    if 'thinking' in conf:
        keep['thinking'] = bool(conf['thinking'])
    json.dump(keep, io.open(CONF, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return keep


def ready():
    return bool(load().get('api_key', '').strip())


def log_usage(conf, usage, tag=''):
    """把这次调用的 token 记一行，方便事后对账。

    这个网关的 flash 模型默认带思维链，reasoning_tokens 按输出计费，
    往往占输出的八成以上 —— 不看这个数就不知道钱花在哪。
    """
    if not usage:
        return
    det = usage.get('completion_tokens_details') or {}
    rec = {'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': conf.get('model', ''),
           'tag': tag or '', 'prompt': usage.get('prompt_tokens', 0),
           'completion': usage.get('completion_tokens', 0),
           'reasoning': det.get('reasoning_tokens', 0)}
    try:
        with io.open(USAGE, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    except Exception:
        pass


def tts_conf(conf=None):
    """配音用的配置。和对话那套分开，互不影响。"""
    c = dict(conf or load())
    return {'engine': (c.get('tts_engine') or 'edge').strip().lower(),
            'edge_voice': (c.get('edge_voice') or '').strip() or 'zh-CN-XiaoxiaoNeural',
            'base_url': (c.get('tts_base_url') or '').strip()
                        or 'https://dashscope.aliyuncs.com/api/v1',
            'model': (c.get('tts_model') or '').strip() or 'qwen3-tts-flash',
            'api_key': (c.get('tts_api_key') or '').strip(),
            'voice': (c.get('tts_voice') or '').strip() or 'Cherry'}


def hard_conf(conf=None):
    """强模型的配置：没配就是普通配置，调用方不用管有没有配。"""
    c = dict(conf or load())
    m = (c.get('hard_model') or '').strip()
    if not m:
        return c
    c['model'] = m
    c['base_url'] = (c.get('hard_base_url') or '').strip() or c['base_url']
    c['api_key'] = (c.get('hard_api_key') or '').strip() or c['api_key']
    return c


def _http_detail(raw):
    """网关报错是一整坨 JSON，取其 message 就够了，别把原始报文糊到界面上。"""
    detail = raw[:200]
    try:
        d2 = json.loads(raw)
        detail = ((d2.get('error') or {}).get('message')
                  or d2.get('message') or detail)
    except Exception:
        pass
    return str(detail)[:120]


def _post(url, key, body, timeout):
    """发请求：先直连，网络层失败再走系统代理，瞬时断连补一轮。

    2026-12-22 实测：Windows 开着系统代理（注册表 127.0.0.1:10809）时，
    千问网关 cn-beijing.maas.qianwenaiapi.com 走代理在 TLS 握手阶段被掐断
    （SSL: UNEXPECTED_EOF_WHILE_READING），直连一秒通；DeepSeek 两条路都通。
    urllib 默认读注册表代理，所以之前「AI 检查」走强模型必挂。
    """
    routes = [('直连', urllib.request.build_opener(urllib.request.ProxyHandler({})))]
    if urllib.request.getproxies():
        routes.append(('系统代理', urllib.request.build_opener()))
    errs = []
    for attempt in range(2):
        for label, opener in routes:
            req = urllib.request.Request(
                url, data=body,
                headers={'Content-Type': 'application/json',
                         'Authorization': 'Bearer ' + key})
            try:
                with opener.open(req, timeout=timeout) as r:
                    txt = r.read().decode('utf-8')
                try:
                    return json.loads(txt)
                except ValueError:
                    errs.append('%s：返回的不是 JSON（%s）' % (label, txt[:40]))
            except urllib.error.HTTPError as e:
                raw = e.read().decode('utf-8', 'ignore')
                msg = '接口返回 %s：%s' % (e.code, _http_detail(raw))
                if e.code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(msg)
                errs.append(msg)
            except (urllib.error.URLError, OSError) as e:
                reason = getattr(e, 'reason', None) or e
                errs.append('%s：%s' % (label, reason))
                if isinstance(reason, (TimeoutError, socket.timeout)) \
                        or 'timed out' in str(reason):
                    continue      # 超时已经等了整个 timeout，别再同一轮重来
        if attempt == 0:
            time.sleep(0.8)
    head = '连不上接口（直连/系统代理都试过）' if len(routes) > 1 else '连不上接口'
    raise RuntimeError('%s：%s' % (head, '；'.join(dict.fromkeys(errs))[-220:]))


def chat(messages, conf=None, temperature=0.2, max_tokens=600, timeout=60,
         tag='', thinking=None, hard=False):
    conf = conf or load()
    if hard:
        conf = hard_conf(conf)
    key = (conf.get('api_key') or '').strip()
    if not key:
        raise RuntimeError('还没填 API Key（网页右侧「设置」里填）')
    payload = {
        'model': conf.get('model') or 'deepseek-flash',
        'messages': messages,
        'temperature': temperature,
        'max_tokens': max_tokens,
    }
    # 关思考：批量造干扰项、审题、压缩解析这类活儿不需要长推理，
    # 开着的话光思考就吃掉八成输出 token
    off = thinking is False or (thinking is None and conf.get('thinking') is False)
    if off:
        payload['enable_thinking'] = False
    body = json.dumps(payload).encode('utf-8')
    d = _post(conf['base_url'].rstrip('/') + '/chat/completions', key, body, timeout)
    log_usage(conf, d.get('usage'), tag)
    return d['choices'][0]['message']['content'].strip()


def test(conf=None, hard=False):
    out = chat([{'role': 'user', 'content': '只回复两个字：可用'}],
               conf=conf, max_tokens=20, hard=hard, tag='test')
    return out
