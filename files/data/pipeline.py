# -*- coding: utf-8 -*-
"""独立进程跑一期：四步流水线，状态写到 status.json。"""
import os, sys, json, time, subprocess, io
import contextlib
import traceback
import settings
import opening

# 四步都是控制台程序，不给 CREATE_NO_WINDOW 就会各弹一个黑框
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = os.path.join(HERE, 'status.json')
VIDEO = settings.video_path()

STEPS = [
    ('选题', [sys.executable, 'pick.py']),
    ('排版画面', [sys.executable, 'make_frames.py']),
    # 截图原来用 node shot.js，改成 Python 版：worker 起不了 node 子进程
    # （退出码 5），而 Python 版在本进程内跑得通，且只依赖系统 Chrome。
    ('截图', [sys.executable, 'shot_py.py', '../video-frames.html', '../frames']),
    ('配音合成', [sys.executable, 'make_video.py']),
    ('封面', [sys.executable, 'make_cover.py']),
]


def _hide():
    """子进程窗口隐藏。不用 CREATE_NO_WINDOW：那个标志配上 python.exe，
    服务里连起二十几次后就会一律返回退出码 5（ACCESS_DENIED）。"""
    if os.name != 'nt':
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    return si


def _run_script_inline(script, log, args=None):
    """在本进程里跑一个 .py 脚本，把它的输出逐行交给 log。

    为什么不起子进程：pipeline 现在跑在常驻 worker 里，而 worker 起的
    子进程一律返回退出码 5（ACCESS_DENIED），出片永远卡在第 2 步。
    同样命令从命令行跑完全正常，所以只能改成进程内执行。

    每个脚本放在独立命名空间里跑，互不污染；sys.argv 临时换成脚本自己的。
    返回 0 表示成功。
    """
    path = os.path.join(HERE, script)
    try:
        with io.open(path, encoding='utf-8') as f:
            src = f.read()
    except Exception as e:
        log('读不到 %s：%s' % (script, e))
        return 1
    ns = {'__name__': '__main__', '__file__': path}
    rc = 0
    _argv = sys.argv
    if args is not None:
        sys.argv = [path] + list(args)     # 脚本里靠 sys.argv 取参数
    try:
        with contextlib.redirect_stdout(_LineLog(log)), \
                contextlib.redirect_stderr(_LineLog(log)):
            exec(compile(src, path, 'exec'), ns)
    except SystemExit as e:
        code = getattr(e, 'code', 0)
        if isinstance(code, str):
            log(code)
            rc = 1
        else:
            rc = int(code or 0)
    except BaseException:
        _tb = traceback.format_exc()
        log(_tb[-1500:])
        # 页面的日志有行数上限，长堆栈会被截掉。完整版另存一份，排查才够用。
        try:
            with io.open(os.path.join(HERE, '_last_error.txt'), 'w',
                         encoding='utf-8') as f:
                f.write('%s\n\n%s' % (script, _tb))
        except Exception:
            pass
        rc = 1
    finally:
        sys.argv = _argv
    return rc


class _LineLog(io.TextIOBase):
    """把写入的内容按行喂给 log()，让进度能实时出现在页面上。"""
    def __init__(self, log):
        self._log = log
        self._buf = ''

    def write(self, s):
        self._buf += s
        while '\n' in self._buf:
            line, self._buf = self._buf.split('\n', 1)
            if line.strip():
                self._log(line.rstrip())
        return len(s)

    def flush(self):
        if self._buf.strip():
            self._log(self._buf.rstrip())
        self._buf = ''


def _py_exe():
    """起子进程用的解释器。

    不用 sys.executable：pipeline 现在跑在常驻 worker 里，而 worker 是
    pythonw.exe 起的，sys.executable 就是 pythonw.exe。pythonw 的子进程
    拿不到有效句柄，实测退出码 5。固定用 python.exe。
    """
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe'):
        alt = exe[:-len('pythonw.exe')] + 'python.exe'
        if os.path.exists(alt):
            return alt
    return exe


def save(**kw):
    st = {}
    if os.path.exists(STATUS):
        try:
            st = json.load(io.open(STATUS, encoding='utf-8'))
        except Exception:
            st = {}
    st.update(kw)
    st['ts'] = time.time()
    json.dump(st, io.open(STATUS, 'w', encoding='utf-8'), ensure_ascii=False)
    return st


def log(line):
    st = save()
    logs = st.get('log', [])
    logs.append(line.rstrip())
    save(log=logs[-500:])


def apply_keep_ids():
    """按审核结果保留题目：网页上勾掉的题在这里被剔除。"""
    ids = os.environ.get('KEEP_IDS', '').strip()
    if not ids:
        return
    keep = {i for i in ids.split(',') if i}
    path = os.path.join(HERE, 'episode.json')
    data = json.load(io.open(path, encoding='utf-8'))
    data = [x for x in data if x['id'] in keep]
    if len(data) < 1:
        raise SystemExit('审核后一道题都不剩')
    for i, x in enumerate(data, 1):
        x['no'] = '%02d' % i
    json.dump(data, io.open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log('按审核结果保留 %d 题' % len(data))


# 出片要的第三方包。环境被重置过一次（WorkBuddy 换 Python 运行时，
# site-packages 只剩 pip），表现是跑到 4/4 才报一句 ModuleNotFoundError，
# 前面三步白跑。所以开跑之前先自检，缺什么一次说清。
NEEDS = [('edge_tts', 'edge-tts'), ('imageio_ffmpeg', 'imageio-ffmpeg'),
         ('PIL', 'pillow'), ('opencc', 'opencc-python-reimplemented')]


def check_deps():
    miss = []
    for mod, pkg in NEEDS:
        try:
            __import__(mod)
        except Exception:
            miss.append(pkg)
    return miss


def main():
    miss = check_deps()
    if miss:
        msg = ('缺 Python 依赖：%s。升级 WorkBuddy 换过 Python 运行时，'
               'site-packages 会被清空。装一下就好：\n'
               'python -m pip install -r requirements.txt' % '、'.join(miss))
        save(status='error', step=0, total=len(STEPS), log=[msg], elapsed=0)
        print(msg)
        raise SystemExit(1)
    voice = os.environ.get('VOICE', 'zh-CN-XiaoxiaoNeural')
    category = os.environ.get('CATEGORY', '综合')
    rate = os.environ.get('RATE', '+22%')
    reuse = os.environ.get('REUSE_PICK') == '1'
    video_name = os.environ.get('VIDEO_NAME') or ''
    final_video = settings.video_path(video_name, os.environ.get('EP_SUBDIR') or '')
    # 开头语在这里定一次，排帧和配音两个子进程都继承同一句
    op = opening.resolve(os.environ.get('OPENING'))
    if reuse:
        STEPS[0] = ('用已审核的题目', [sys.executable, '-c', 'pass'])
    # STEP_ONLY：只跑指定的第几步（1 起）。服务端逐步调度时用——
    # 每步一个全新 worker 进程，因为进程起过 Chrome 之后再起 ffmpeg 会 rc=5。
    _only = os.environ.get('STEP_ONLY', '').strip()
    # 逐步调度时每一步都会重新执行本文件：不能清掉前面几步的日志，
    # 否则页面上只剩最后一步（失败时除了一句「没有生成视频文件」什么都看不到）。
    _prev_log = []
    if _only:
        try:
            _prev_log = json.load(io.open(STATUS, encoding='utf-8')).get('log') or []
        except Exception:
            _prev_log = []
    _kw = dict(status='running', total=len(STEPS), log=_prev_log,
               video='', video_name=os.path.basename(final_video),
               topic=os.environ.get('TOPIC', ''),
               elapsed=0, voice=voice, category=category, opening=op)
    if not _only:
        _kw['step'] = 0
    save(**_kw)
    if _only in ('', '1'):
        log('开场：%s' % op)
    t0 = time.time()
    ok = True
    for i, (name, cmd) in enumerate(STEPS, 1):
        if _only and str(i) != _only:
            continue
        save(step=i)
        log('=== %d/%d %s ===' % (i, len(STEPS), name))
        # reuse 模式下第 1 步是空的（题目已经审好），不用真起进程。
        # 起进程这一步在服务里已被证实会失效（见 _hide 的说明），能省就省。
        if cmd and cmd[-1] == 'pass' and '-c' in cmd:
            continue
        # 第一项若是解释器路径，换成 python.exe（见 _py_exe 的说明）
        if cmd and cmd[0] == sys.executable:
            cmd = [_py_exe()] + cmd[1:]

        # Python 脚本步骤直接在进程内跑，不起子进程。
        # 原因：本进程（worker）往下起的子进程会返回退出码 5（ACCESS_DENIED），
        # 实测这里 100% 失败，而同样命令从命令行跑完全正常。
        # 只有「截图」那一步是 node，没法在进程内跑，保留子进程。
        script = cmd[1] if len(cmd) > 1 else ''
        if script.endswith('.py') and os.path.exists(os.path.join(HERE, script)):
            code = _run_script_inline(script, log, cmd[2:])
            if code != 0:
                log('!!! 这一步失败（返回 %s），停下' % code)
                ok = False
                break
            if i == 1:
                try:
                    apply_keep_ids()
                except SystemExit as e:
                    log(str(e))
                    ok = False
                    break
            continue
        # PYTHONUNBUFFERED=1：子进程的 stdout 是管道，默认块缓冲（8KB 才刷一次），
        # 于是「配音合成」那四分钟里一行都传不到这里，用户以为卡死了。
        # 实测 20 题跑完才一次性涌出来。强制行缓冲，进度就能实时看到。
        _env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
        p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, env=_env,
                             encoding='utf-8', errors='ignore', bufsize=1,
                             startupinfo=_hide())
        for line in p.stdout:
            line = line.rstrip()
            if line:
                log(line)
        if p.wait() != 0:
            log('!!! 这一步失败（退出码 %s），停下' % p.returncode)
            ok = False
            break
        if i == 1:
            try:
                apply_keep_ids()
            except SystemExit as e:
                log(str(e))
                ok = False
                break
    if _only:
        # 逐步调度：最终状态由服务端定（它还要核对视频文件在不在），
        # 这里只把成败用退出码传回去。
        # 2026-12-22：以前这一步失败也正常返回（退出码 0），服务端以为过了，
        # 接着跑封面，最后只报一句「没有生成视频文件」，真实报错被吞掉。
        save(elapsed=round(time.time() - t0, 1))
        if not ok:
            raise SystemExit(1)
    else:
        save(status='done' if ok else 'error',
             video=final_video if ok else '',
             elapsed=round(time.time() - t0, 1))
        if not ok:
            raise SystemExit(1)
    if not _only or _only == str(len(STEPS)):
        log('完成，用时 %.1f 秒' % (time.time() - t0))


if __name__ == '__main__':
    main()
