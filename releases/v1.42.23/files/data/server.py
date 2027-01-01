# -*- coding: utf-8 -*-
"""本地出片服务：无锁无线程，状态全部走 status.json，流水线跑在独立进程里。"""
import os, sys, json, re, uuid, subprocess, http.server, socketserver, urllib.parse, webbrowser, time
import io
import contextlib
import threading
import ai_client, ai_check, bg, settings, caption, opening, bank_fix, tag_bank, version
import updater
import pick
import make_video
import ledger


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


# 后台起子进程时不要弹黑框。原来只给了 DETACHED_PROCESS，它只是「不继承父进程的控制台」，
# 而 python/node 本身是控制台程序，系统照样会新开一个窗口 —— 点「生成视频」后跳出来的
# 那几个 CMD 就是这么来的。CREATE_NO_WINDOW 才是真的不给窗口。
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('PORT', '8848'))
# 预览用的互斥锁：pick.py 会写 episode.json，两个请求同时跑会互相锁死（退出码 5）
_PREVIEW_LOCK = threading.Lock()


class _PickResult(object):
    """跟 subprocess.CompletedProcess 同形状，调用处不用改。"""
    def __init__(self, returncode, stdout='', stderr=''):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


_WORKER = {'p': None}
# worker 只有一个信箱，请求必须排队，否则两个任务会互相覆盖
_WORKER_LOCK = threading.Lock()
_TASK = os.path.join(HERE, '_task.json')
_TASK_RESULT = os.path.join(HERE, '_task_result.json')


def _worker_alive():
    """worker 是 launch.py 起的独立进程，服务这边看不到它。
    用一个心跳文件判断：worker 每跑完一个任务会写结果文件带 pid，还带时间戳。"""
    try:
        with open(_TASK_RESULT, encoding='utf-8') as f:
            d = json.load(f)
        return time.time() - (d.get('ts') or 0) < 86400
    except Exception:
        return False


def _restart_worker():
    """让守护换一个全新的 worker，并等它就绪。

    为什么每轮出片前要换：worker 起过 Chrome（十几个子进程）之后，
    自身再起任何子进程都返回 rc=5（ACCESS_DENIED），出片必挂在配音合成。
    清掉 Chrome 也不恢复，只有换进程才行。
    就绪判断靠 worker 启动时写的 _worker_pid.txt（内容变化即换新了）。
    """
    pidfile = os.path.join(HERE, '_worker_pid.txt')
    try:
        with open(pidfile, encoding='utf-8') as f:
            old = f.read().strip()
    except Exception:
        old = ''
    try:
        with open(os.path.join(HERE, '_worker_reboot.txt'), 'w', encoding='utf-8') as f:
            f.write('1')
    except Exception:
        return
    for _ in range(150):                # 最多等 30 秒
        time.sleep(0.2)
        try:
            with open(pidfile, encoding='utf-8') as f:
                now = f.read().strip()
        except Exception:
            continue
        if now and now != old:
            time.sleep(0.3)             # 让它把模块加载完
            return


_SCREEN_LOCK = threading.Lock()


def _run_inline(script, env=None):
    """在服务进程里直接执行一个脚本（用来跑截图和配音合成这两步）。

    为什么不交给 worker：worker 里起过 Chrome 之后，它自己再起 ffmpeg
    就一律返回 rc=5，出片必挂在配音合成。服务进程起子进程是正常的。
    脚本读的是 os.environ，所以 env 要先临时写进去，跑完还原。
    """
    path = os.path.join(HERE, script)
    try:
        with open(path, encoding='utf-8') as f:
            src = f.read()
    except Exception as e:
        return _PickResult(1, '', '读不到 %s：%s' % (script, e))
    old = {}
    for k, v in (env or {}).items():
        old[k] = os.environ.get(k)
        os.environ[k] = str(v)
    ns = {'__name__': '__main__', '__file__': path}
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exec(compile(src, path, 'exec'), ns)
        return _PickResult(0, buf.getvalue(), '')
    except SystemExit as e:
        code = getattr(e, 'code', 0)
        if isinstance(code, str):
            return _PickResult(1, buf.getvalue(), code)
        return _PickResult(int(code or 0), buf.getvalue(), '')
    except BaseException:
        import traceback
        return _PickResult(1, buf.getvalue(), traceback.format_exc()[-800:])
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _run_pipeline_steps(env):
    """出片：四步各用一个全新的 worker 进程。

    为什么不整条交出去：截图那步会拉起 Chrome（十几个子进程），
    之后同一个进程再起 ffmpeg 就一律返回 rc=5，第 4 步必挂。
    一个任务一个进程，每步都是干净的，代价只是多加载几次题库（一两秒）。
    pipeline.py 支持 STEP_ONLY 参数只跑某一步。
    """
    import pipeline
    # 不再重启 worker：重拉 worker 是从守护进程起新进程，而在某些情况下
    # （从桌面快捷方式启动的那条链）这个动作会一直返回 rc=5，反而把 worker
    # 弄死、形成「起了就死」的死循环。宁可让第二轮出片自己重试一次。
    names = [s[0] for s in pipeline.STEPS]
    total = len(names)
    _save_status(status='running', step=0, total=total, log=[],
                 video='', video_name=os.environ.get('VIDEO_NAME', ''))
    for i, name in enumerate(names, 1):
        _status_update(step=i)
        _status_log('=== %d/%d %s ===' % (i, total, name))
        e = dict(env, STEP_ONLY=str(i))
        # 分工（2026-12-22 实测后定）：
        #   截图 / 封面：要起 Chrome —— 放在服务进程里直接跑（服务起 Chrome 正常）
        #   配音合成：要起 ffmpeg —— 交回常驻 worker 里 exec（worker 没起过 Chrome，
        #     ffmpeg 起得来）；不能让服务跑完 Chrome 再起 ffmpeg，那样一律 rc=5，
        #     也不能让服务直接起 python 子进程，同样被拦（rc=5）。
        if name in ('截图', '封面'):
            with _SCREEN_LOCK:
                r = _run_inline('step_wrap.py', e)
        else:
            r = _run_pick(e, 'pipeline.py')
        for line in (r.stdout or '').splitlines():
            if line.strip():
                _status_log(line.rstrip())
        if r.returncode != 0:
            _status_log('!!! 这一步失败（rc=%s），停下' % r.returncode)
            if not (r.stdout or '').strip() and not (r.stderr or '').strip():
                _status_log('（这一步没有任何输出就退出了，多半是子进程没起来）')
            # 把失败原因也带上，别只留一个 error 让人猜
            if (r.stderr or '').strip():
                _status_log((r.stderr or '').strip()[-400:])
            _save_status(status='error')
            return
    # 只有真出了文件才算 done。之前只看「四步都跑完」，
    # 中途某步其实失败了也会被标成 done，用户点完发现没视频。
    try:
        import settings
        _vid = settings.video_path(env.get('VIDEO_NAME') or '',
                                   env.get('EP_SUBDIR') or '')
    except Exception:
        _vid = os.path.join(os.path.dirname(HERE),
                            env.get('VIDEO_NAME') or 'episode-01.mp4')
    if not os.path.exists(_vid):
        _status_log('!!! 没有生成视频文件，标记为失败')
        _save_status(status='error')
        return
    # 真出了文件才写档案。失败的出片不占期号，下一期还是同一个号。
    try:
        _no, _added = ledger.commit_pending()
        if _no:
            _status_log('档案已记录：第 %d 期（%s）' %
                        (_no, '新期' if _added else '更新'))
    except Exception as e:
        _status_log('!!! 档案写入失败：%s' % str(e)[:120])
    _save_status(status='done', video=_vid)


def _status_log(line):
    try:
        with open(STATUS, encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        d = {}
    logs = d.get('log') or []
    logs.append(line)
    d['log'] = logs[-500:]
    d['ts'] = time.time()
    try:
        with open(STATUS, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _status_update(**kw):
    try:
        with open(STATUS, encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        d = {}
    d.update(kw)
    d['ts'] = time.time()
    try:
        with open(STATUS, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _save_status(**kw):
    _status_update(**kw)


def _run_pick(env, script=None):
    """把任务交给常驻 worker，同步等结果。

    走文件而不是管道：worker 由 launch.py 启动、服务是另一个独立进程，
    两者不是父子关系。也不能让服务自己起 worker——服务的子孙进程起不动
    （连起二十几次后一律退出码 5，见 launch.py 里 start() 的说明）。
    """
    with _WORKER_LOCK:
        tid = uuid.uuid4().hex[:12]
        try:
            tmp = _TASK + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'id': tid, 'env': env, 'script': script,
                           'ts': time.time()}, f, ensure_ascii=False)
            os.replace(tmp, _TASK)
        except Exception as e:
            return _PickResult(1, '', '写任务失败：%s' % str(e)[:150])

        deadline = time.time() + 900
        while time.time() < deadline:
            time.sleep(0.15)
            try:
                with open(_TASK_RESULT, encoding='utf-8') as f:
                    d = json.load(f)
            except Exception:
                continue
            if str(d.get('id')) != tid:
                continue
            import base64
            out = base64.b64decode(d.get('out') or '').decode('utf-8', 'ignore')
            return _PickResult(0 if d.get('ok') else 1, out, d.get('note') or '')
        return _PickResult(1, '', '出题进程没响应（任务超时）。'
                                  '请双击桌面图标重新启动一次。')
STATUS = os.path.join(HERE, 'status.json')
FILL_STATUS = os.path.join(HERE, 'ai-fill-status.json')
VIDEO = os.path.join(os.path.dirname(HERE), 'episode-01.mp4')
PICKDIR_OUT = os.path.join(HERE, '_pickdir.txt')
MAKE_STATUS = os.path.join(HERE, '_make_status.json')
MAKE_LOG = os.path.join(HERE, '_make_topic.log')
HISTORY = os.path.join(HERE, 'history.json')
MAX_HISTORY = 30
# 用户还没生成视频时的采纳/编辑先落这里，出片时并进那一期，免得改了半天查不到
PENDING_EDITS = os.path.join(HERE, 'pending-edits.json')


def video_file():
    """成品在哪：先用这次生成留下的真实路径，再退回设置里的默认名。

    以前成片名写死 episode-01.mp4，现在一期一个名字，
    不看 status.json 就会永远把上一期当作这一期。
    """
    try:
        st = json.load(open(STATUS, encoding='utf-8'))
        v = (st.get('video') or '').strip()
        if v and os.path.exists(v):
            return v
    except Exception:
        pass
    p = settings.video_path()
    if p and os.path.exists(p):
        return p
    return VIDEO if os.path.exists(VIDEO) else ''


def _video_dirs():
    ds = []
    d = settings.load().get('out_dir')
    if d and os.path.isdir(d):
        ds.append(os.path.normpath(d))
    root = os.path.dirname(HERE)
    if root not in ds:
        ds.append(root)
    return ds


def _video_names():
    out = set()
    for d in _video_dirs():
        try:
            for n in os.listdir(d):
                if n.lower().endswith('.mp4') and os.path.isfile(os.path.join(d, n)):
                    out.add(n)
        except Exception:
            pass
    return out


def next_video_name(theme):
    """主题+两位编号。编号按输出目录里已有的同名前缀往下排，绝不覆盖旧片。"""
    base = re.sub(r'[\\/:*?"<>|\r\n\t]+', '', (theme or '').strip()) or '未命名'
    base = base[:40]
    pat = re.compile(r'^' + re.escape(base) + r'(\d+)\.mp4$', re.I)
    mx = 0
    for n in _video_names():
        m = pat.match(n)
        if m:
            try:
                mx = max(mx, int(m.group(1)))
            except ValueError:
                pass
    return '%s%02d.mp4' % (base, mx + 1)


OUT_SEQ_FILE = os.path.join(HERE, '_out_seq.txt')
VIDEO_BASENAME = '视频.mp4'      # 期文件夹里的视频统一叫这个名（2026-12-19 用户定）


def next_out_seq():
    """期文件夹前缀的全局流水号：01、02、03……跨主题连续递增。

    取「输出目录里已有文件夹的最大前缀」和「上次用掉的号」两者较大的 +1，
    这样删了文件夹也不会回退重号（用户要求序号一直递增下去）。
    文件夹名格式：{两位流水}、{主题}（{YYYYMMDD}）
    """
    mx = 0
    for base in _video_dirs():
        try:
            for n in os.listdir(base):
                m = re.match(r'^(\d+)、', n)
                if m and os.path.isdir(os.path.join(base, n)):
                    mx = max(mx, int(m.group(1)))
        except Exception:
            pass
    try:
        mx = max(mx, int(io.open(OUT_SEQ_FILE, encoding='utf-8').read().strip() or 0))
    except Exception:
        pass
    nxt = mx + 1
    try:
        io.open(OUT_SEQ_FILE, 'w', encoding='utf-8').write(str(nxt))
    except Exception:
        pass
    return nxt


def _history_items_from_ids(ids):
    """旧历史只存了 id，按题库和当前审核区把完整题目补回来。"""
    by = {}
    try:
        for x in bank_items():
            if x.get('id'):
                by[x['id']] = x
    except Exception:
        pass
    try:
        for x in json.load(open(os.path.join(HERE, 'episode.json'), encoding='utf-8')):
            if x.get('id'):
                by.setdefault(x['id'], x)
    except Exception:
        pass
    return [by[i] for i in ids if i in by]


def load_history():
    """读历史并补齐旧记录缺的字段。最多 30 期，超出的丢掉。"""
    raw = []
    if os.path.exists(HISTORY):
        try:
            raw = (json.load(open(HISTORY, encoding='utf-8')) or {}).get('episodes') or []
        except Exception:
            raw = []
    base_ts = os.path.getmtime(HISTORY) if os.path.exists(HISTORY) else time.time()
    changed = False
    eps = []
    for i, ep in enumerate(raw):
        e = dict(ep)
        if not e.get('key'):
            e['key'] = 'old-%s-%s' % (i, uuid.uuid4().hex[:6])
            changed = True
        if not e.get('ts'):
            # 旧记录没有日期，按历史文件的修改时间倒推，标成「补录」免得装作精确
            e['ts'] = base_ts - (len(raw) - i) * 60
            e['ts_guess'] = True
            changed = True
        e.setdefault('topic', '')
        e.setdefault('ids', [])
        e.setdefault('items', [])
        e.setdefault('video', '')
        e.setdefault('caption', None)
        if not e['items'] and e['ids']:
            its = _history_items_from_ids(e['ids'])
            if its:
                e['items'] = its
                changed = True
        eps.append(e)
    eps = eps[-MAX_HISTORY:]
    if changed or len(eps) != len(raw):
        save_history(eps)
    return eps


def save_history(eps):
    json.dump({'episodes': list(eps)[-MAX_HISTORY:]},
              open(HISTORY, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def find_history(key):
    for e in load_history():
        if str(e.get('key')) == str(key or ''):
            return e
    return None


def _opt_text(o):
    return (o.get('v') or '') if isinstance(o, dict) else str(o)


def history_payload(e):
    cap = e.get('caption')
    v = e.get('video') or ''
    p = settings.video_path(v) if v and not os.path.isabs(v) else v
    # AI 检查结果随样题快照存着，这里给个计数：历史列表一眼看出这期查过没有、
    # 有几道被判了问题，不用点进去翻
    _ais = [x.get('ai') for x in (e.get('items') or []) if x.get('ai')]
    _bad = sum(1 for a in _ais
               if (a.get('verdict') or 'keep') != 'keep' or a.get('error'))
    return {'key': e.get('key'), 'ts': e.get('ts'), 'ts_guess': bool(e.get('ts_guess')),
            'topic': e.get('topic') or '',
            'count': len(e.get('items') or e.get('ids') or []),
            'ids': e.get('ids') or [], 'video': v,
            'video_exists': bool(p and os.path.exists(p)),
            'has_caption': bool(cap and (cap.get('lead') or cap.get('title')
                                         or cap.get('body'))),
            'caption': cap or None,
            'ai_count': len(_ais), 'ai_bad': _bad,
            'edits_count': len(e.get('edits') or [])}


def _load_pending_edits():
    if not os.path.exists(PENDING_EDITS):
        return []
    try:
        d = json.load(open(PENDING_EDITS, encoding='utf-8'))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _save_pending_edits(rows):
    json.dump(list(rows)[-200:], open(PENDING_EDITS, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)


def record_edit(body):
    """把一次「采纳」或「编辑后保存」挂到历史期。

    有 history_key 就直接挂那期；没有就先存待归属，等点生成视频时按主题并入。
    同时留下 AI 原建议和改前/改后文本 —— 原来只有改后解析落在 bank-fix.json，
    隔几天翻历史看不出这期改了哪几道、当时 AI 建议了什么。
    """
    qid = str(body.get('id') or '').strip()
    if not qid:
        return ''
    f = body.get('fields') or {}
    ai = body.get('ai') or {}
    if not isinstance(ai, dict):
        ai = {}
    note = str(body.get('note') or '')
    kind = 'edit' if (body.get('kind') == 'edit' or '编辑后保存' in note) else 'adopt'
    rec = {'ts': time.time(), 'id': qid,
           'stem': str(body.get('origin') or '')[:200], 'kind': kind,
           'suggestion': str(ai.get('expl_new') or '')[:300],
           'reason': str(ai.get('reason') or '')[:200],
           'verdict': str(ai.get('verdict') or '')[:20],
           'before': str(body.get('before') or '')[:300],
           'after': str(f.get('expl') or '')[:300],
           'backfilled': False}
    key = str(body.get('history_key') or '').strip()
    if key:
        eps = load_history()
        hit = next((e for e in eps if str(e.get('key')) == key), None)
        if hit:
            hit.setdefault('edits', []).append(rec)
            save_history(eps)
            return key
    rows = _load_pending_edits()
    rows.append(dict(rec, topic=str(body.get('topic') or '')[:60],
                     history_key=key))
    _save_pending_edits(rows)
    return ''


def attach_ai_to_history(items, key='', topic=''):
    """把 AI 检查结果写回历史期的样题快照。

    样题没出片之前没有历史期，检查结果只在页面上用；出过片又回头检查的，
    按 key 或主题找回那一期补上，否则隔天翻历史只看得到题干，
    看不到当时 AI 说了什么。
    """
    by = {}
    for x in items or []:
        if x.get('id') and x.get('ai'):
            by[str(x['id'])] = x['ai']
    if not by:
        return 0
    eps = load_history()
    hit = None
    if key:
        hit = next((e for e in eps if str(e.get('key')) == str(key)), None)
    if hit is None and topic:
        # 同主题可能有好几期：挑含这批题、且最近的那一期
        want = set(by)
        for e in reversed(eps):
            if (e.get('topic') or '').strip() != topic:
                continue
            ids = {str(y.get('id')) for y in (e.get('items') or [])}
            if ids & want:
                hit = e
                break
    if hit is None:
        return 0
    n = 0
    for y in (hit.get('items') or []):
        a = by.get(str(y.get('id')))
        if a:
            y['ai'] = a
            n += 1
    if n:
        save_history(eps)
    return n


_TOPICS_CACHE = {'ts': 0, 'data': None}


def topics_payload(ttl=120):
    """专题清单。数量按「真正能抽出来的题」算，不是标签上的原始数——
    标签 31 道、过完去重和题干校验只剩 11 道，只显示 31 就是骗人。"""
    import collections
    import time as _t
    if _TOPICS_CACHE['data'] and _t.time() - _TOPICS_CACHE['ts'] < ttl:
        return _TOPICS_CACHE['data']
    tags = tag_bank.load_tags()
    jd, op = pick.load()
    # 最近几期用过的题会被跳过，这里也要扣掉，不然下拉说 37 道、实际只出 15 道
    used = pick.used_recently(pick.history())
    ok = (pick.pool_filter(op, used, False)
          + pick.pool_filter(jd, used, False, need_opts=False))
    alive = {x['id'] for x in ok}
    cnt = collections.Counter()
    for qid, ent in tags.items():
        if qid not in alive:
            continue
        for k in ent:
            cnt[k] += 1
    stop = {'中国', '我国', '世界', '科技', '文化', '历史', '常识', '人类', '其他'}
    data = {'list': [{'name': k, 'count': c} for k, c in cnt.most_common()
                     if c >= 8 and k not in stop], 'min': 8}
    _TOPICS_CACHE.update(ts=_t.time(), data=data)
    return data


def read_status():
    if not os.path.exists(STATUS):
        v = video_file()
        return {'status': 'done' if v else 'idle',
                'step': 0, 'total': 4, 'log': [], 'elapsed': 0, 'video': v}
    try:
        st = json.load(open(STATUS, encoding='utf-8'))
    except Exception:
        return {'status': 'idle', 'step': 0, 'total': 4, 'log': [], 'elapsed': 0, 'video': ''}
    # 进程意外死掉时，别让页面永远转圈
    if st.get('status') == 'running' and time.time() - st.get('ts', 0) > 600:
        st['status'] = 'error'
        st.setdefault('log', []).append('超时没有更新，进程可能已退出')
    return st


def read_fill():
    if not os.path.exists(FILL_STATUS):
        return {'status': 'idle'}
    try:
        return json.load(open(FILL_STATUS, encoding='utf-8'))
    except Exception:
        return {'status': 'idle'}


def running():
    st = read_status()
    return st.get('status') == 'running' and time.time() - st.get('ts', 0) < 600


PREVIEW_ARGS = {'category': '综合', 'count': '20', 'topic': '', 'exclude': '',
                'bands': '', 'keywords': ''}   # bands=补哪几档；keywords=围绕什么出


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ('/', '/index.html'):
            body = open(os.path.join(HERE, 'ui.html'), 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == '/status':
            st = read_status()
            st['log'] = st.get('log', [])[-200:]
            self._json(st)
            return
        if path == '/video':
            st = read_status()
            v = st.get('video') or ''
            if not v or not os.path.exists(v):
                v = video_file()
            if not v or not os.path.exists(v):
                self._json({'error': '还没生成'}, 404)
                return
            size = os.path.getsize(v)
            self.send_response(200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(size))
            self.send_header('Content-Disposition', 'inline; filename="episode.mp4"')
            self.end_headers()
            try:
                with open(v, 'rb') as f:
                    while True:
                        chunk = f.read(262144)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except (ConnectionResetError, BrokenPipeError):
                pass
            return
        if path == '/preview':
            self.do_preview()
            return
        if path == '/ai-fill-status':
            self._json(read_fill())
            return
        if path == '/make-status':
            d = {}
            if os.path.exists(MAKE_STATUS):
                try:
                    d = json.load(open(MAKE_STATUS, encoding='utf-8'))
                except Exception:
                    pass
            st = _make_state.get((PREVIEW_ARGS.get('topic') or '').strip()) or {}
            p = st.get('proc')
            # running 标记要等下次点「出样题」才靠 poll() 复位，这里直接查进程，
            # 否则补题早结束了接口还报 running=True，排查时会被误导
            d['running'] = bool(st.get('running')) and (p is not None and p.poll() is None)
            d['rounds'] = int(st.get('rounds') or 0)
            self._json(d)
            return
        if path == '/history':
            eps = load_history()
            self._json({'ok': True, 'episodes': [history_payload(e) for e in reversed(eps)],
                        'max': MAX_HISTORY})
            return
        if path == '/history-detail':
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            key = (q.get('key') or [''])[0]
            e = find_history(key)
            if not e:
                self._json({'ok': False, 'msg': '这条记录不在了'}, 404)
                return
            items = []
            tags = tag_bank.load_tags()
            for x in (e.get('items') or []):
                y = dict(x)
                y['opts'] = [_opt_text(o) for o in (y.get('opts') or [])]
                y.setdefault('expl', '')
                # 旧历史是从题库补回的快照，没带标签；不补的话页面上会
                # 把每道题都标成「不属于本专题」，纯属误报
                y.setdefault('tags', tags.get(y.get('id'), {}))
                items.append(y)
            for i, x in enumerate(items, 1):
                x['no'] = '%02d' % i
            self._json({'ok': True, 'episode': history_payload(e),
                        'items': items, 'edits': e.get('edits') or []})
            return
        if path == '/ai-config':
            c = ai_client.load()
            tc = ai_client.tts_conf(c)
            self._json({'base_url': c['base_url'], 'model': c['model'],
                        'has_key': bool((c.get('api_key') or '').strip()),
                        'key_tail': (c.get('api_key') or '')[-4:],
                        'hard_model': c.get('hard_model', ''),
                        'hard_base_url': c.get('hard_base_url', ''),
                        'has_hard_key': bool((c.get('hard_api_key') or '').strip()),
                        'tts_engine': tc['engine'],
                        'tts_base_url': tc['base_url'],
                        'tts_model': tc['model'],
                        'tts_voice': tc['voice'],
                        'edge_voice': tc['edge_voice'],
                        'has_tts_key': bool(tc['api_key']),
                        'tts_key_tail': tc['api_key'][-4:] if tc['api_key'] else ''})
            return
        if path == '/bank-fix':
            self._json(bank_fix.stats())
            return
        if path == '/topics':
            self._json(topics_payload())
            return
        if path == '/bank-stats':
            try:
                self._json(bank_stats())
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:120]})
            return
        if path == '/changelog':
            self._json({'version': version.current(), 'records': version.tail(30)})
            return
        if path == '/update-check':
            # 在线更新：查 GitHub 更新仓库的 latest.json（多线路兜底）。
            # force=1 绕过 5 分钟缓存；结果里带 pid 给前端判断重启后换没换进程。
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            force = (qs.get('force') or [''])[0] == '1'
            try:
                r = updater.check(force=force)
            except Exception as e:
                r = {'ok': False, 'msg': '检查更新失败：%s' % str(e)[:140],
                     'current': version.current()}
            r['pid'] = os.getpid()
            self._json(r)
            return
        if path == '/update-ping':
            # 更新后前端轮询这个：pid 变新了说明服务已经重启成新版
            self._json({'ok': True, 'pid': os.getpid(), 'version': version.current()})
            return
        if path == '/openings':
            self._json({'list': opening.OPENINGS})
            return
        if path == '/settings':
            conf = settings.load()
            self._json({'out_dir': conf['out_dir'],
                        'default_dir': os.path.dirname(HERE),
                        'video': video_file()})
            return
        if path == '/pick-dir-result':
            p = ''
            if os.path.exists(PICKDIR_OUT):
                try:
                    p = open(PICKDIR_OUT, encoding='utf-8-sig').read().strip()
                except Exception:
                    p = ''
                try:
                    os.remove(PICKDIR_OUT)
                except Exception:
                    pass
            self._json({'path': p})
            return
        if path == '/bg':
            conf = bg.load()
            self._json({'style': conf['style'], 'file': conf['file'],
                        'scrim': conf['scrim'],
                        'presets': bg.presets(),
                        'files': [dict(f, url='/bg-file/' + f['name']) for f in bg.listing()]})
            return
        if path.startswith('/theme-shot/'):
            # 点「预览」看的那张大图，1080×1920 原尺寸
            name = os.path.basename(urllib.parse.unquote(path[len('/theme-shot/'):]))
            p2 = os.path.join(HERE, 'previews', 'shot', name)
            if not name or not os.path.exists(p2):
                self._json({'error': '没有这张预览图'}, 404)
                return
            data = open(p2, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'max-age=86400')
            self.end_headers()
            self.wfile.write(data)
            return
        if path == '/tts-preview.wav':
            fp = os.path.join(HERE, 'tts-preview.wav')
            if not os.path.exists(fp):
                self._json({'error': '还没生成试听音频'}, 404)
                return
            data = open(fp, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'audio/wav')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)
            return
        if path.startswith('/theme-thumb/'):
            name = os.path.basename(urllib.parse.unquote(path[len('/theme-thumb/'):]))
            p = os.path.join(bg.THUMB_DIR, name)
            if not name or not os.path.exists(p):
                self._json({'error': '没有这张缩略图'}, 404)
                return
            data = open(p, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'max-age=86400')
            self.end_headers()
            self.wfile.write(data)
            return
        if path.startswith('/bg-file/'):
            name = os.path.basename(urllib.parse.unquote(path[len('/bg-file/'):]))
            p = bg.path_of(name)
            if not name or not os.path.exists(p):
                self._json({'error': '没有这张图'}, 404)
                return
            data = open(p, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'max-age=86400')
            self.end_headers()
            self.wfile.write(data)
            return
        self._json({'error': 'not found'}, 404)

    def do_preview(self, pa):
        # pa 必须是这个请求自己的参数快照，不能读模块级的 PREVIEW_ARGS：
        # 那是所有线程共用的，页面一轮询就被别人覆盖，pick.py 会拿着别人的
        # topic/exclude 去跑，表现为退出码 5、零输出，再被误判成「题库没题」。
        # 锁只管串行（pick.py 会写 episode.json，并发写会互相锁死）。
        with _PREVIEW_LOCK:
            return self._preview_locked(pa)

    def _preview_locked(self, pa):
        st = read_status()
        if st.get('status') == 'running':
            self._json({'ok': False, 'msg': '正在生成中，等一下'})
            return
        _topic_for_relax = (pa.get('topic') or '').strip()
        _tag_filter = (pa.get('tag') or '').strip()
        env = dict(os.environ, CATEGORY=pa.get('category', '综合'),
                   COUNT=pa.get('count', '5'),
                   TOPIC=_topic_for_relax,
                   TOPIC_MODE=pa.get('mode') or 'auto',
                   EXCLUDE_IDS=pa.get('exclude') or '',
                   BANDS=pa.get('bands') or '',
                   KW=pa.get('keywords') or '',
                   TAG_FILTER=_tag_filter,
                   # 题不够先联网补；只有补题确实尽力了才允许放宽排重把老题放回来。
                   # 限定标签模式下补题帮不上忙（按主题现出的题不带这个标签），
                   # 也不该偷偷放宽排重把老题放回来，要严格按标签池算。
                   ALLOW_RELAX='0' if _tag_filter else
                               ('1' if make_exhausted(_topic_for_relax) else '0'),
                   NO_HISTORY='1')   # 试看样题不算用掉，别占用排重
        r = _run_pick(env)
        _target = int(pa.get('count') or 20)
        _topic = (pa.get('topic') or '').strip()
        if r.returncode != 0:
            # 诊断留档：pick.py 在服务里失败、手动跑却成功时，没这行只能瞎猜
            try:
                with io.open(os.path.join(HERE, '_preview_fail.txt'), 'w',
                             encoding='utf-8') as _f:
                    _f.write('rc=%s\ntopic=%s\ncount=%s\nEXCLUDE=%s\nBANDS=%s\n'
                             'KW=%s\n--- stdout ---\n%s\n--- stderr ---\n%s\n'
                             % (r.returncode, _topic, _target,
                                pa.get('exclude'), pa.get('bands'),
                                pa.get('keywords'),
                                (r.stdout or '')[-2000:], (r.stderr or '')[-2000:]))
            except Exception:
                pass
            # 题库里这个主题的题不够 → 现抓资料补，别直接报错
            # 限定标签模式下不补：补题是按主题现出的，不会带上这个标签
            if pa.get('tag'):
                _msg = (r.stderr or '').strip() or (
                    '限定标签「%s」里抽不出够一期的题'
                    % pa['tag'].replace(',', '、'))
                self._json({'ok': False, 'msg': _msg})
                return
            staged = (start_make_topic(_topic, _target, force=pa.get('force'),
                                       bands=pa.get('bands') or '',
                                       keywords=pa.get('keywords') or '')
                      if _topic else False)
            if staged:
                self._json({'ok': False, 'making': True, 'have': 0,
                            'msg': ('「%s」正在按资料补题，再等一会儿' % _topic)
                                   if staged == 'running' else
                                   ('题库里「%s」的题不够，正在按资料自动补（约两分钟）' % _topic)})
                return
            base = ((r.stdout or r.stderr) or '').strip()[-240:]
            err, added = make_last_error(_topic)
            if err:
                # 关键词/指定档位的失败要说清是「这个词没戏」，不要在前面挂一段
                # pick.py 的原始报错——用户看到的是两句互相打架的话。
                if pa.get('keywords'):
                    base = ('围绕「%s」没出成题：%s'
                            % (pa['keywords'].replace(',', '、'), err))
                elif pa.get('bands'):
                    _bn = {'easy': '简单', 'mid': '中等', 'hard': '困难'}
                    base = ('%s题补不上：%s'
                            % ('/'.join(_bn.get(b, b) for b
                                        in pa['bands'].split(',') if b), err))
                else:
                    base += '｜本轮补题未完成：' + err + '（点「再补 N 道」重试）'
            elif added:
                base += '｜上一轮补题已入库 %d 道，仍不够一期' % added
            elif pa.get('keywords'):
                base = ('围绕「%s」没出成题：词条里没有这些词对应的可靠事实，'
                        '或者出出来的题和库里已有的重复。换个更常见的说法试试。'
                        % pa['keywords'].replace(',', '、'))
            elif pa.get('bands'):
                _bn = {'easy': '简单', 'mid': '中等', 'hard': '困难'}
                base = ('「%s」的%s题已经出完了：补了几轮，新出的全和库里已有的重复。'
                        '这一档确实没有可补的题，要么补其他难度，要么换个主题。'
                        % (_topic, '/'.join(_bn.get(b, b) for b
                                             in pa['bands'].split(',') if b)))
            self._json({'ok': False, 'msg': base})
            return
        items = json.load(open(os.path.join(HERE, 'episode.json'), encoding='utf-8'))
        # 出得比要的少：先试着补，补过了还不够就把现有的交出去。
        # 差一两道（不到一成）不补了——去重和配额难免吃个一两道，
        # 为这个等两分钟补题不值，直接给出 19 道让用户看着办。
        _short_ok = len(items) >= _target - max(1, _target // 10)
        staged = start_make_topic(_topic, _target - len(items), items,
                                  force=pa.get('force'),
                                  bands=pa.get('bands') or '',
                                  keywords=pa.get('keywords') or '') \
            if (_topic and len(items) < _target and not _short_ok
                and not pa.get('tag')) else False
        if staged:
            self._json({'ok': False, 'making': True, 'have': len(items),
                        'msg': ('「%s」正在按资料补题（现有 %d 道），再等一会儿' % (_topic, len(items)))
                               if staged == 'running' else
                               ('题库只有 %d 道，正在补（约两分钟）' % len(items))})
            return
        tags = tag_bank.load_tags()
        for x in items:
            x['tags'] = tags.get(x.get('id'), {})
        self._json({'ok': True, 'items': items, 'log': (r.stdout or '').strip(),
                    'topic': pa.get('topic') or ''})


    def _body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            return json.loads(self.rfile.read(n) or b'{}') if n else {}
        except Exception:
            return {}

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == '/settings':
            body = self._body()
            conf = settings.load()
            if 'out_dir' in body:
                d = (body.get('out_dir') or '').strip().strip('"')
                if d and not os.path.isdir(d):
                    self._json({'ok': False, 'msg': '这个文件夹不存在：%s' % d})
                    return
                conf['out_dir'] = d
                settings.save(conf)
            self._json({'ok': True, 'out_dir': conf['out_dir']})
            return
        if path == '/update-apply':
            # 下载并应用新版文件。正在出片不更新；写入完成后稍等片刻自动拉起
            # data/launch.py（它发现代码戳变旧 → 杀掉旧服务/worker → 起新服务）。
            body = self._body()
            if running():
                self._json({'ok': False, 'msg': '正在生成视频，等这一轮结束再更新'})
                return
            try:
                res = updater.apply(expected=body.get('version') or '')
            except Exception as e:
                res = {'ok': False, 'msg': '更新出错：%s' % str(e)[:140]}
            if res.get('ok') and res.get('restart'):
                updater.restart_later(1.2)
            self._json(res)
            return
        if path == '/pick-dir':
            # tkinter 在这套 Python 里没有，改用系统自带的文件夹选择框；
            # 对话框会阻塞，所以单独起一个进程，结果写到临时文件等页面来取
            if os.path.exists(PICKDIR_OUT):
                try:
                    os.remove(PICKDIR_OUT)
                except Exception:
                    pass
            ps = os.path.join(HERE, 'pickdir.ps1')
            subprocess.Popen(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass',
                              '-File', ps, PICKDIR_OUT],
                             cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             startupinfo=_hide(), close_fds=True)
            self._json({'ok': True})
            return
        if path == '/bank-fix':
            body = self._body()
            try:
                n = bank_fix.set_patch(body.get('id'), body.get('fields') or {})
                # 网页上的每次改动都进口味档案，跟对话里提的意见同等对待
                try:
                    import taste
                    f = body.get('fields') or {}
                    act = 'rewrite' if any(k in f for k in ('stem', 'opts', 'ans')) else 'fix_expl'
                    taste.log(body.get('id'), body.get('origin') or '', act,
                              [f['stem']] if f.get('stem') else [],
                              body.get('note') or '网页改题', batch='web')
                except Exception:
                    pass
                recorded_in = record_edit(body)
                self._json({'ok': True, 'patched': n, 'recorded_in': recorded_in})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:160]})
            return
        if path == '/bank-search':
            body = self._body()
            try:
                self._json(bank_search(body.get('q'), int(body.get('limit') or 60)))
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:120], 'total': 0, 'items': []})
            return
        if path == '/bank-drop':
            body = self._body()
            try:
                n = bank_fix.add_drop(body.get('ids') or [])
                try:
                    import taste
                    rows = body.get('items') or [{'id': i} for i in (body.get('ids') or [])]
                    for x in rows:
                        taste.log(x.get('id'), x.get('stem') or '', 'drop', [],
                                  body.get('note') or '网页删除', batch='web')
                except Exception:
                    pass
                self._json({'ok': True, 'dropped': n})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:160]})
            return
        if path == '/bank-restore':
            # 误删了题能捞回来。bank-drop.json 只是逻辑删除，题库里的题一直在，
            # 从名单里摘掉就恢复抽中资格。
            body = self._body()
            ids = [str(x) for x in (body.get('ids') or []) if x]
            try:
                bank_fix.remove_drop(ids)
                try:
                    import taste
                    for i in ids:
                        taste.log(i, '', 'restore', [], '网页恢复', batch='web')
                except Exception:
                    pass
                self._json({'ok': True, **bank_fix.stats()})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:160]})
            return
        if path == '/bank-undo':
            body = self._body()
            bank_fix.undo(body.get('id'))
            self._json({'ok': True, **bank_fix.stats()})
            return
        if path == '/tag-set':
            body = self._body()
            try:
                n = tag_bank.set_tags(body.get('id'), body.get('tags') or {})
                self._json({'ok': True, 'count': n})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:160]})
            return
        if path == '/open-folder':
            body = self._body()
            key = (body.get('key') or '').strip()
            v = (body.get('video') or '').strip()
            if key and not v:
                e = find_history(key)
                v = (e.get('video') or '') if e else ''
            if v:
                # 历史里的文件名/路径必须落在输出目录或项目根目录，且是 mp4
                p = v if os.path.isabs(v) else settings.video_path(v)
                p = os.path.normpath(p)
                allow = [os.path.normpath(os.path.dirname(HERE))]
                d = settings.load().get('out_dir')
                if d and os.path.isdir(d):
                    allow.append(os.path.normpath(d))
                folder = os.path.dirname(p)
                safe = (p.lower().endswith('.mp4') and
                        any(os.path.normcase(folder) == os.path.normcase(x) or
                            os.path.normcase(os.path.dirname(folder)) == os.path.normcase(x)
                            for x in allow))
                if safe:
                    if os.path.exists(p):
                        # os.startfile 走 ShellExecute，跟双击文件夹一样稳。
                        # 别用 Popen(['explorer', '/select,'+p], startupinfo=_hide())：
                        # SW_HIDE 会把窗口藏掉，只剩后台进程，用户什么都看不到；
                        # 去掉 SW_HIDE 后 /select 在这台机器上又经常开到「此电脑」。
                        os.startfile(folder)
                        self._json({'ok': True, 'path': p,
                                    'msg': '已在资源管理器打开：' + folder})
                    elif os.path.isdir(folder):
                        os.startfile(folder)
                        self._json({'ok': True, 'path': folder,
                                    'msg': '视频不在原位置，已打开它所在的文件夹'})
                    else:
                        self._json({'ok': False, 'msg': '视频文件夹不在了'})
                    return
            v = video_file()
            if v and os.path.exists(v):
                os.startfile(os.path.dirname(v) or HERE)
                self._json({'ok': True, 'path': v,
                            'msg': '已在资源管理器打开视频所在文件夹'})
                return
            d = settings.load().get('out_dir') or os.path.dirname(HERE)
            if os.path.isdir(d):
                os.startfile(d)
                self._json({'ok': True, 'path': d, 'msg': '还没生成视频，已打开输出文件夹'})
                return
            self._json({'ok': False, 'msg': '找不到视频，输出文件夹也不在了'})
            return
        if path == '/history-caption':
            if not ai_client.ready():
                self._json({'ok': False, 'msg': '先在「设置」里填 API Key'})
                return
            body = self._body()
            e = find_history(body.get('key'))
            if not e:
                self._json({'ok': False, 'msg': '这条记录不在了'}, 404)
                return
            cap = e.get('caption')
            if cap and (cap.get('lead') or cap.get('title') or cap.get('body')) \
                    and not body.get('force'):
                self._json({'ok': True, 'caption': cap, 'generated': False,
                            'episode': history_payload(e)})
                return
            items = e.get('items') or []
            if not items:
                self._json({'ok': False, 'msg': '这条记录没有样题快照，没法写文案'})
                return
            try:
                # 第一行用这一期配音真正念的整句（永久档案里有），不再让文案
                # 生成时另挑一句短句拼——那句跟视频里听到的经常不是同一句。
                _i, _led = ledger.find(key=e.get('key'), video=e.get('video'))
                _speech = (_led or {}).get('opening_speech') or ''
                d = caption.make(items, body.get('category') or '综合',
                                 topic=e.get('topic') or '', speech=_speech)
                d['ts'] = time.time()
                eps = load_history()
                for x in eps:
                    if str(x.get('key')) == str(e.get('key')):
                        x['caption'] = d
                save_history(eps)
                try:
                    ledger.update_caption(e.get('key'), d)
                except Exception:
                    pass
                self._json({'ok': True, 'caption': d, 'generated': True,
                            'episode': history_payload(e)})
            except Exception as ex:
                self._json({'ok': False, 'msg': str(ex)[:200]})
            return
        if path == '/caption':
            if not ai_client.ready():
                self._json({'ok': False, 'msg': '先在「设置」里填 API Key'})
                return
            body = self._body()
            items = body.get('items') or []
            if not items:
                try:
                    items = json.load(open(os.path.join(HERE, 'episode.json'), encoding='utf-8'))
                except Exception:
                    items = []
            if not items:
                self._json({'ok': False, 'msg': '还没有题目，先出样题'})
                return
            try:
                # 第一行取本期出片时记下的配音整句。status.json 是全局的，
                # 主题对不上说明是上一期留下的，别拿错——让 caption 现拼一句。
                _st = {}
                try:
                    with open(STATUS, encoding='utf-8') as f:
                        _st = json.load(f)
                except Exception:
                    pass
                _topic = (body.get('topic') or '').strip()
                _speech = ''
                if _topic and _topic == (_st.get('topic') or '').strip():
                    _speech = (_st.get('opening') or '').strip()
                d = caption.make(items, body.get('category') or '综合',
                                 topic=_topic, speech=_speech)
                self._json({'ok': True, 'count': len(items), **d})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:200]})
            return
        if path == '/bg':
            body = self._body()
            conf = bg.load()
            if body.get('style'):
                conf['style'] = body['style']
            if 'file' in body:
                conf['file'] = body.get('file') or ''
            if body.get('scrim') is not None:
                conf['scrim'] = body['scrim']
            keep = bg.save(conf)
            self._json({'ok': True, **keep})
            return
        if path == '/bg-upload':
            # 原始字节上传，不走 JSON：base64 会多三成体积，手机拍的图能到十几兆
            n = int(self.headers.get('Content-Length') or 0)
            if n <= 0:
                self._json({'ok': False, 'msg': '没收到图'})
                return
            if n > 24 * 1024 * 1024:
                self._json({'ok': False, 'msg': '图太大了，控制在 20MB 以内'})
                return
            data = self.rfile.read(n)
            try:
                up = bg.save_upload(data)
                name = up['name']
            except Exception as e:
                self._json({'ok': False, 'msg': '这张图打不开：%s' % str(e)[:80]})
                return
            conf = bg.load()
            conf['style'] = 'custom'
            conf['file'] = name
            conf['scrim'] = up['scrim']   # 亮度算出来的，不用人调
            bg.save(conf)
            self._json({'ok': True, 'file': name, 'scrim': up['scrim'],
                        'url': '/bg-file/' + name})
            return
        if path == '/bg-del':
            body = self._body()
            name = os.path.basename(body.get('file') or '')
            p = bg.path_of(name)
            if name and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
            conf = bg.load()
            if conf.get('file') == name:
                conf['style'] = 'ink'
                conf['file'] = ''
                bg.save(conf)
            self._json({'ok': True})
            return
        if path == '/ai-config':
            body = self._body()
            cand = dict(ai_client.load())
            for k in ('base_url', 'model', 'api_key'):
                if body.get(k):
                    cand[k] = body[k].strip()
            # 强模型这三个是「清空即关闭」，所以要区别对待空值
            for k in ('hard_model', 'hard_base_url', 'hard_api_key'):
                if k in body:
                    cand[k] = (body[k] or '').strip()
            # 配音这一组同理：允许清空（切回 edge 时把 Key 抹掉是正常操作）
            for k in ('tts_engine', 'tts_base_url', 'tts_model',
                      'tts_api_key', 'tts_voice', 'edge_voice'):
                if k in body:
                    cand[k] = (body[k] or '').strip()

            msg = ''
            if body.get('test'):
                # 先测后存：任何一个不通就不落盘，免得把能用的配置覆盖坏
                ok_all, parts = True, []
                try:
                    ai_client.test(cand)
                    parts.append('普通模型 %s 正常' % cand['model'])
                except Exception as e:
                    ok_all = False
                    parts.append('普通模型 %s 失败：%s' % (cand['model'], str(e)[:90]))
                hm = (cand.get('hard_model') or '').strip()
                if hm:
                    try:
                        ai_client.test(cand, hard=True)
                        parts.append('强模型 %s 正常' % hm)
                    except Exception as e:
                        ok_all = False
                        parts.append('强模型 %s 失败：%s' % (hm, str(e)[:90]))
                # 配音也要测，不然用户以为存上了、到出片才发现不通
                tc = ai_client.tts_conf(cand)
                if tc['engine'] == 'qwen':
                    if not tc['api_key']:
                        ok_all = False
                        parts.append('配音模型没填 API Key')
                    else:
                        try:
                            tmp = os.path.join(HERE, 'tts-check.wav')
                            make_video.tts_qwen('配音测试。', tmp)
                            _sz = os.path.getsize(tmp) if os.path.exists(tmp) else 0
                            try:
                                os.remove(tmp)
                            except OSError:
                                pass
                            if _sz < 800:
                                raise RuntimeError('返回的音频是空的')
                            parts.append('配音 %s 正常' % tc['model'])
                        except Exception as e:
                            ok_all = False
                            parts.append('配音 %s 失败：%s' % (tc['model'], str(e)[:120]))
                else:
                    parts.append('配音走 edge-tts（免费）')
                msg = '；'.join(parts)
                if not ok_all:
                    self._json({'ok': False, 'msg': msg + '（未保存，改完再试）',
                                'base_url': cand['base_url'], 'model': cand['model'],
                                'has_key': bool(cand.get('api_key', '').strip())})
                    return
            ai_client.save(cand)
            self._json({'ok': True, 'msg': msg or '已保存',
                        'base_url': cand['base_url'], 'model': cand['model'],
                        'has_key': bool(cand.get('api_key', '').strip())})
            return
        if path == '/ai-fill':
            if not ai_client.ready():
                self._json({'ok': False, 'msg': '先在设置里填 API Key'})
                return
            st = read_fill()
            if st.get('status') == 'running' and time.time() - st.get('started', 0) < 1800:
                self._json({'ok': False, 'msg': '正在补，等它跑完'})
                return
            json.dump({'status': 'running', 'total': 0, 'done': 0, 'fail': 0,
                       'started': time.time(), 'msg': '启动中'},
                      open(FILL_STATUS, 'w', encoding='utf-8'), ensure_ascii=False)
            subprocess.Popen([sys.executable, 'ai_fill.py'], cwd=HERE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             startupinfo=_hide(), close_fds=True)
            self._json({'ok': True})
            return
        if path == '/tts-test':
            # 试听：用当前配音配置合成一句话，返回音频文件路径 + 耗时。
            # 只用来验证 Key 通不通、音色对不对，不碰视频流程。
            body = self._body()
            txt = (body.get('text') or '李世民是哪个朝代的？答案是唐朝。').strip()
            cand = dict(ai_client.load())
            for k in ('tts_engine', 'tts_base_url', 'tts_model',
                      'tts_api_key', 'tts_voice'):
                if body.get(k):
                    cand[k] = body[k].strip()
            # 前端传的键叫 voice，服务端要的是 tts_voice。原来只读了 voice
            # 变量却没赋值，于是每次都用存档里那个音色——用户选田叔（男声），
            # 听到的还是 Cherry（女声）。两个键都认。
            _v = (body.get('tts_voice') or body.get('voice') or '').strip()
            if _v:
                cand['tts_voice'] = _v
            tc = ai_client.tts_conf(cand)
            if tc['engine'] != 'qwen':
                self._json({'ok': False, 'msg': '当前走的是 edge-tts，免费但音色是播音腔。'
                                                '要用千问请先在设置里填配音 API Key'})
                return
            if not tc['api_key']:
                self._json({'ok': False, 'msg': '配音 API Key 还没填'})
                return
            out = os.path.join(HERE, 'tts-preview.wav')
            t0 = time.time()
            try:
                make_video.tts_qwen(txt, out, tc)
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:200]})
                return
            cost = len(txt) / 10000.0 * 1.2      # 按 flash 档 1.2 元/万字符估
            self._json({'ok': True, 'file': '/tts-preview.wav',
                        'secs': round(time.time() - t0, 1),
                        'chars': len(txt), 'cost': round(cost, 4),
                        'msg': '合成成功：%d 字，%s 秒，约 %.3f 元'
                               % (len(txt), round(time.time() - t0, 1), cost)})
            return
        if path == '/ai-check':
            if not ai_client.ready():
                self._json({'ok': False, 'msg': '先在设置里填 API Key'})
                return
            body = self._body()
            items = body.get('items') or []
            if not items:
                self._json({'ok': False, 'msg': '没有可检查的题'})
                return
            try:
                res = ai_check.check_items(items, workers=4)
                # 出过片再检查的，结果补进那期历史；没出片就是空操作
                try:
                    attach_ai_to_history(res, (body.get('history_key') or '').strip(),
                                         (body.get('topic') or '').strip())
                except Exception:
                    pass
                self._json({'ok': True, 'items': res})
            except Exception as e:
                self._json({'ok': False, 'msg': str(e)[:200]})
            return
        if path == '/preview':
            try:
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
            except Exception:
                body = {}
            # 每个请求自己一份，不写模块级的 PREVIEW_ARGS（多线程会互相覆盖）
            # 关键词：逗号分隔，最多 6 个，太长的截掉
            _kw = [k.strip()[:10] for k in str(body.get('keywords') or '').replace('，', ',')
                   .replace('、', ',').split(',') if k.strip()]
            # 限定标签：逗号/顿号分隔，最多 3 个
            _tag = [k.strip()[:16] for k in str(body.get('tag') or '').replace('，', ',')
                    .replace('、', ',').split(',') if k.strip()]
            _pa = {
                'category': body.get('category') or '综合',
                'count': str(body.get('count') or 5),
                'topic': (body.get('topic') or '').strip(),
                'mode': body.get('mode') or 'auto',
                'exclude': ','.join(body.get('exclude') or []),
                # 「再补 N 道」按钮传 force：同一个主题已经补过两轮了，用户还要就再来一轮
                'force': bool(body.get('force')),
                'bands': ','.join(b for b in (body.get('bands') or [])
                                  if b in ('easy', 'mid', 'hard')),
                'keywords': ','.join(_kw[:6]),
                'tag': ','.join(_tag[:3]),
            }
            self.do_preview(_pa)
            return
        if path != '/generate':
            self._json({'error': 'not found'}, 404)
            return
        if running():
            self._json({'ok': False, 'msg': '正在生成中，等一下'})
            return
        try:
            n = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(n) or b'{}') if n else {}
        except Exception:
            body = {}
        full = body.get('items') or []
        # 背景选好就落盘，make_frames 从 bg.json 读
        if body.get('bg'):
            conf = bg.load()
            b = body['bg']
            conf['style'] = b.get('style') or conf['style']
            conf['file'] = b.get('file') or ''
            if b.get('scrim') is not None:
                conf['scrim'] = b['scrim']
            bg.save(conf)
        if full:
            for i, x in enumerate(full, 1):
                x['no'] = '%02d' % i
            json.dump(full, open(os.path.join(HERE, 'episode.json'), 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
            keep = ','.join(x['id'] for x in full)
        else:
            keep = body.get('ids') or ''
        # 开头语不再让人选：输入了主题就按固定句式生成
        theme = (body.get('theme') or body.get('topic') or '').strip()
        n_items = len(full) if full else int(body.get('count') or 20)

        # 视频文件统一叫「视频.mp4」，区分靠外面的期文件夹，文件名不再带主题编号。
        video_name = VIDEO_BASENAME

        # 两个号，别混：
        #   _ep_no   该主题自己的第几期（封面「第N期」、开头语用它），按档案里同主题数量算。
        #   _out_seq 全局流水号（文件夹前缀 01、02、03……），跨主题一直递增。
        # 只有前端明确带 history_key（重生成历史里某一期）才沿用原期号原文件夹；
        # 普通点「生成视频」一律算同主题新一期、新文件夹——之前按视频文件名找档案，
        # 同主题第二次出片会撞上旧记录、复用第 1 期并覆盖文件夹（2026-12-19 修复）。
        _ep_key = str(body.get('history_key') or '').strip()
        _led_idx, _led_old = ledger.find(_ep_key) if _ep_key else (-1, None)
        _ep_edits = []
        import datetime as _dt
        _ep_sub = ''
        if _led_old:
            try:
                _ep_no = int(_led_old.get('no') or 1)
            except (TypeError, ValueError):
                _ep_no = 1
            _ep_key = _led_old.get('key') or _ep_key
            _ov = (_led_old.get('video') or '').replace('\\', '/')
            if '/' in _ov:
                _old_sub = _ov.rsplit('/', 1)[0]
            else:
                _old_sub = ''
            if _old_sub:
                _ep_sub = _old_sub          # 重生成同一期：回原文件夹，不占新号
            elif theme:
                _ep_sub = '%02d、%s（%s）' % (next_out_seq(), theme,
                                             _dt.date.today().strftime('%Y%m%d'))
        else:
            _ep_no = ledger.next_no(theme)
            _ep_key = _ep_key or uuid.uuid4().hex[:10]
            if theme:
                _ep_sub = '%02d、%s（%s）' % (next_out_seq(), theme,
                                             _dt.date.today().strftime('%Y%m%d'))
        _rel_video = (_ep_sub + '/' + video_name) if _ep_sub else video_name

        # 限定标签（样题页那个输入框）：有值的话封面期号下面加一行「XXX篇」。
        # 从历史里重新生成时前端会把标签框清空，这里回落到那一期档案里记的 tag。
        _tag_parts = [k.strip()[:16] for k in str(body.get('tag') or '').replace('，', ',')
                      .replace('、', ',').split(',') if k.strip()]
        _cover_tag = ','.join(_tag_parts[:3])
        if not _cover_tag and _led_old:
            _cover_tag = str(_led_old.get('tag') or '').strip()

        # 真正开始出片才算用掉这一期，记进历史参与后续排重
        # 2026-12-01：配音句 = 固定句式 + 随机一句（只影响声音，封面不动）。
        # 必须算在记账之前——历史里要记下这一期用的短句，下一期才好排除。
        _tail = ''
        if theme:
            _recent = []
            try:
                for _e in (load_history() or [])[-2:]:
                    _o = (_e.get('opening') or '').strip()
                    if _o:
                        _recent.append(_o)
            except Exception:
                pass
            _tail = opening.pick_fresh(_recent)

        try:
            _ids = [x.get('id') for x in full if x.get('id')] if full else []
            if not _ids:
                _k = body.get('ids') or ''
                _ids = [x for x in (_k.split(',') if isinstance(_k, str) else _k) if x]
            if _ids:
                eps = load_history()
                _key = (body.get('history_key') or '').strip()
                _old = next((e for e in eps if str(e.get('key')) == _key), None)
                # 出片前的采纳/编辑这时才有归属：指定期的归指定期，没指定的按主题归新一期
                _taken, _rest = [], []
                for _r in _load_pending_edits():
                    _rk = str(_r.get('history_key') or '')
                    _match = ((_rk and _rk == _key and _old) or
                              (not _rk and (_r.get('topic') or '') == theme))
                    if _match:
                        _r.pop('topic', None)
                        _r.pop('history_key', None)
                        _taken.append(_r)
                    else:
                        _rest.append(_r)
                if _taken:
                    _save_pending_edits(_rest)
                _ep_edits = list(_taken)
                if _old:
                    _changed = (_old.get('ids') or []) != _ids
                    _old['ids'] = list(_ids)
                    if full:
                        _old['items'] = full
                    if _changed:
                        _old['caption'] = None   # 换了题，旧文案就作废
                    _old['video'] = _rel_video
                    if _taken:
                        _old.setdefault('edits', []).extend(_taken)
                    _old['regenerated_at'] = time.time()
                else:
                    eps.append({'key': _ep_key, 'ts': time.time(),
                                'topic': theme, 'ids': list(_ids),
                                'items': full or _history_items_from_ids(_ids),
                                'video': _rel_video, 'caption': None,
                                'voice': body.get('voice') or '',
                                'rate': body.get('rate') or '', 'count': n_items,
                                'opening': _tail,
                                'edits': _taken})
                save_history(eps)
        except Exception:
            pass
        # 主题场固定句式：页面那个隐藏的 opening 下拉框默认选中第一句预置语，
        # 传上来会把这句盖掉，所以有主题时一律用固定句式，不看前端传值。
        # _tail 在上面记账之前就算好了，这里直接复用——重算一次会挑到另一句，
        # 于是「历史记的是A、实际念的是B」，排除逻辑就失效了。
        if theme:
            opening_text = opening.compose(theme, n_items, _tail, ep=_ep_no)
            opening_cover = opening.cover_head(theme, n_items, ep=_ep_no)
            print('[开头语] %s' % opening_text, flush=True)
        else:
            opening_text = (body.get('opening') or '').strip()
            opening_cover = ''
        # 配音音色：走千问时用设置里那个（tts_voice），首页传的 voice 只在 edge 下算数。
        # 原来这里只看 body.voice，设置里选什么音色出片都不管用。
        _tc0 = ai_client.tts_conf()
        _voice = (_tc0['voice'] if _tc0['engine'] == 'qwen'
                  else (_tc0['edge_voice'] or body.get('voice'))) \
                 or 'zh-CN-XiaoxiaoNeural'
        # 档案先备着，等流水线真出了视频文件再落盘（见 _run_pipeline_steps）。
        # 试生成样题不走 /generate，不会污染档案。
        try:
            _pb = bg.load()
            ledger.save_pending({
                'key': _ep_key, 'topic': theme, 'no': _ep_no,
                'video': _rel_video, 'count': n_items,
                'ids': list(keep) if isinstance(keep, list) else
                       [x for x in str(keep or '').split(',') if x],
                'items': full,
                'opening_speech': opening_text, 'opening_tail': _tail,
                'opening_cover': opening_cover,
                'tag': _cover_tag,
                'voice': _voice, 'rate': body.get('rate') or '+22%',
                'bg': _pb.get('style') or '', 'edits': _ep_edits,
                'intro': bool(body.get('intro')),
                'version': version.current(),
            })
        except Exception:
            pass
        env = dict(os.environ,
                   VOICE=_voice,
                   CATEGORY=body.get('category') or '综合',
                   RATE=body.get('rate') or '+22%',
                   OPENING=opening_text,
                   OPENING_COVER=opening_cover,
                   TOPIC=theme,
                   VIDEO_NAME=video_name,
                   EP_SUBDIR=_ep_sub,
                   EP_NO=str(_ep_no),
                   OPENING_TAIL=_tail,
                   EP_TAG=_cover_tag,
                   NO_HISTORY='1',   # 历史由服务端统一记，pick.py 别再写一份旧的
                   # 片头默认不做（用户 2026-12-08 定）。网页上勾了「做」才传 1。
                   NO_INTRO='0' if body.get('intro') else '1',
                   # 版式：默认竖版，网页上选「横版」才走 1920×1080。
                   ORIENT='land' if (body.get('orient') or '') == 'land' else 'port',
                   TOPIC_MODE=body.get('mode') or ('pure' if theme else 'auto'),
                   KEEP_IDS=','.join(keep) if isinstance(keep, list) else keep,
                   REUSE_PICK='1' if body.get('reuse') else '0')
        json.dump({'status': 'running', 'step': 0, 'total': 4, 'log': [],
                   'video': '', 'video_name': video_name, 'topic': theme,
                   'elapsed': 0, 'ts': time.time()},
                  open(STATUS, 'w', encoding='utf-8'), ensure_ascii=False)
        # 出片交给 worker 跑。注意是一步一个 worker（见 _run_pipeline_steps）：
        # 同一个进程起过 Chrome 之后，再起 ffmpeg 就一律 rc=5，所以每步都换新进程。
        threading.Thread(target=_run_pipeline_steps, args=(env,),
                         daemon=True).start()
        self._json({'ok': True})


# ── 题库浏览 ──
# 出题不再让人选分类和标签，这些数据挪到「题库」页供查阅。
# 题库九千多道，每次请求都重读十二个 json 太慢，加一分钟缓存。
_bank_cache = {'ts': 0.0, 'items': []}


def bank_items(ttl=60):
    import dedup
    if _bank_cache['items'] and time.time() - _bank_cache['ts'] < ttl:
        return _bank_cache['items']
    items = dedup.load_bank()
    _bank_cache['items'] = items
    _bank_cache['ts'] = time.time()
    return items


def bank_stats():
    from collections import Counter
    items = bank_items()
    topics = Counter(x.get('topic') or '未分类' for x in items)
    srcs = Counter(x.get('src') or '未知' for x in items)
    tags = []
    p = os.path.join(HERE, 'bank-tags.json')
    if os.path.exists(p):
        try:
            t = json.load(open(p, encoding='utf-8'))
            c = Counter()
            for v in t.values():
                for ent in v:
                    c[ent] += 1
            tags = [[k, n] for k, n in c.most_common(40)]
        except Exception:
            pass
    return {'total': len(items),
            'by_topic': [[k, n] for k, n in topics.most_common(24)],
            'by_src': [[k, n] for k, n in srcs.most_common(16)],
            'tags': tags}


def bank_search(q, limit=60):
    q = (q or '').strip()
    if not q:
        return {'total': 0, 'items': []}

    def as_text(o):
        return o.get('v', '') if isinstance(o, dict) else str(o)

    hit = []
    for x in bank_items():
        if q in (x.get('stem') or ''):
            hit.append(x)
            continue
        for o in (x.get('opts') or []):
            if q in as_text(o):
                hit.append(x)
                break
    out = [{'id': x.get('id'), 'stem': x.get('stem'), 'ans': x.get('ans'),
            'topic': x.get('topic'), 'src': x.get('src'),
            'opts': [as_text(o) for o in (x.get('opts') or [])]} for x in hit[:limit]]
    return {'total': len(hit), 'items': out}


def make_exhausted(topic):
    """该主题的联网补题是否已经尽力，可以放行「逐级放宽」了。

    主线规则：题不够先补，补不出来才允许把老题放回来。判断依据两条，满足其一即可：
      1. 已经补到轮次上限（3 轮）；
      2. 上一轮补题明确失败（429 / 抓词条失败 / 一道没过）——再补也是白等。
    注意补题还在跑的时候不能放行：那轮可能马上就补够了。
    """
    if not topic:
        return False
    st = _make_state.get(topic.strip()) or {}
    p = st.get('proc')
    if p is not None and p.poll() is None:
        return False
    if int(st.get('rounds') or 0) >= 3:
        return True
    err, _ = make_last_error(topic)
    return bool(err)


def make_last_error(topic):
    """读补题子进程留下的状态：最近一轮是不是失败了、原因是什么。

    只看 10 分钟内、主题对得上、且确实走到「结束」的记录，
    别把上次秦始皇的 429 甩到这次李白上，也别把还在跑的当成失败。
    """
    if not os.path.exists(MAKE_STATUS):
        return '', 0
    try:
        d = json.load(open(MAKE_STATUS, encoding='utf-8'))
    except Exception:
        return '', 0
    if (d.get('topic') or '').strip() != (topic or '').strip():
        return '', 0
    if time.time() - d.get('ts', 0) > 600:
        return '', 0
    if d.get('phase') != '结束':
        return '', 0
    if d.get('ok'):
        return '', int(d.get('added') or 0)
    return (d.get('error') or '未知原因')[:160], 0


# 题库不够时按主题现抓资料补题。同一主题三分钟内只跑一次，防连点。
_make_state = {}


def start_make_topic(topic, n, existing=(), force=False, bands='', keywords=''):
    """返回值：True=刚启动 / 'running'=上一轮还在跑 / False=不补了或没主题。

    返回 'running' 很关键：前端拿到它应该继续等，而不是把 pick.py 那句
    「全库只有 N 道能出」当成最终结果甩给用户——用户会以为补题功能又坏了。

    补题最多跑两轮：一个历史人物能挖的大众知识点本来就有限，死磕下去
    只是把「答不上来的细节题」越挖越多。两轮还不够就把现有的交出去，
    用户点「再补」时 force=True，可以强制再来一轮。
    """
    if not topic:
        return False
    st = _make_state.get(topic) or {}
    # 上一轮的子进程已经退出 → 状态复位，允许补下一轮。
    # 原来这个 running 标记设了就从没清过，于是补完的 240 秒内再点，都会走到
    # 下面那个 return False，前端只能显示原始报错。
    p = st.get('proc')
    if p is not None and p.poll() is not None:
        st['running'] = False
        _make_state[topic] = st
    if st.get('running') and time.time() - st.get('ts', 0) < 300:
        return 'running'
    # 上一轮补题已经结束但失败了（模型 429 / 抓词条失败 / 一道没过）：
    # 别再自动重跑一轮，白等两分钟还会把限流撞得更死。把原因交给 do_preview 显示，
    # 用户点「再补 N 道」(force) 才重试。
    if not force and st.get('rounds', 0) >= 1:
        err, _ = make_last_error(topic)
        if err:
            return False
    if force:
        st['rounds'] = 0
    # 两轮常常补不满一期（实测汉武帝：库里 11 道，一轮补 8 道还是差一道），
    # 三轮才够。再多就是硬挖冷门细节了。
    if st.get('rounds', 0) >= 3:
        return False
    _make_state[topic] = {'running': True, 'ts': time.time(),
                          'rounds': st.get('rounds', 0) + 1}
    # 2026-12-03：补题固定一次列 20 道（用户定的口径）。原来按缺口 1.5~2 倍
    # 算，再乘 make_stems 的 1.6 倍列题量，缺口 2 道时只列 6 道，查重一筛就
    # 全灭。固定 20 道后，哪怕查重和补选项砍掉大半也还能剩够用的；多出来
    # 的不再丢弃，make_stems 会把可用题全部入库，下期直接能抽。
    want = 20
    # 2026-12-03：自动补题走新链路 make_stems.py（先列题干+答案、查重、
    # 再补干扰项），正常的 make_topic.py 不动。新链路不再按知识点逐个出完整
    # 四选一，所以缺口放大倍数要收敛——它也查重，但不会像旧链路那样卡在
    # cap_type / fact 太短上。
    args = [sys.executable, 'make_stems.py', topic, '--n', str(want), '--save']
    # 缺的是哪一档就只补哪一档：删了道简单题，补一道难的对这期没用
    if bands:
        args += ['--bands', bands]
    if keywords:
        args += ['--keywords', keywords]
    # 本期已经选好的题交给子进程，让新生成的题避开它们的考点——
    # 不传的话补题必然和刚出的题撞（用户实测：8 道里三组重复）
    if existing:
        try:
            ap = os.path.join(HERE, '_avoid.json')
            json.dump([{'stem': x.get('stem'), 'opts': x.get('opts'), 'ans': x.get('ans')}
                       for x in existing], open(ap, 'w', encoding='utf-8'), ensure_ascii=False)
            args += ['--avoid', ap]
        except Exception:
            pass
    try:
        # 输出留档：补题失败时原来全丢进 DEVNULL，服务端和用户都看不到原因
        logf = open(MAKE_LOG, 'w', encoding='utf-8')
        # 强制子进程用 utf-8 输出。它继承的编码可能是 GBK（系统代码页 936），
        # 一碰到 ✓ 这类字符就抛 UnicodeEncodeError，整轮补题当场崩掉、
        # 一道题都不入库（诸葛亮那次就是这样，日志只剩一句 codec 报错）。
        _env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
        proc = subprocess.Popen(args, cwd=HERE, stdout=logf, env=_env,
                                stderr=subprocess.STDOUT, startupinfo=_hide(), close_fds=True)
    except Exception:
        _make_state[topic] = {'running': False, 'ts': time.time()}
        return False
    # 留下进程句柄和日志文件句柄（不留住的话文件对象会被 GC 关掉，子进程写不进去）
    _make_state[topic] = {'running': True, 'ts': time.time(),
                          'rounds': _make_state.get(topic, {}).get('rounds', 1),
                          'proc': proc, 'logf': logf}
    return True


def _code_stamp():
    """核心代码的最新修改时间。

    用来判断「正在跑的进程里是不是旧代码」——服务是长驻的，改完 py
    点图标不会重启（端口活着 launch 就直接跳过），用户看到的就是
    改动「没生效」。launch.py 拿这个戳跟 _boot.json 里记的比。
    """
    names = ('server.py', 'caption.py', 'opening.py', 'pick.py',
             'make_topic.py', 'make_stems.py', 'ai_client.py', 'ai_options.py',
             'point_dedup.py', 'ledger.py', 'step_wrap.py', 'ui.html')
    ts = 0
    for n in names:
        p = os.path.join(HERE, n)
        if os.path.exists(p):
            ts = max(ts, os.path.getmtime(p))
    return ts


def _mark_boot():
    """记下这次启动的 pid 和代码戳，launch 下次靠它判断要不要重启。"""
    try:
        json.dump({'pid': os.getpid(), 'ts': time.time(), 'stamp': _code_stamp()},
                  io.open(os.path.join(HERE, '_boot.json'), 'w', encoding='utf-8'))
    except Exception:
        pass


def main():
    os.chdir(HERE)
    _mark_boot()
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(('127.0.0.1', PORT), Handler) as httpd:
        httpd.daemon_threads = True
        print('出片台： http://127.0.0.1:%d' % PORT)
        if not os.environ.get('NOBROWSER'):
            try:
                webbrowser.open('http://127.0.0.1:%d' % PORT)
            except Exception:
                pass
        httpd.serve_forever()


if __name__ == '__main__':
    main()
