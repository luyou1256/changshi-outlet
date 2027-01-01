# -*- coding: utf-8 -*-
"""双击启动：服务没在跑就在后台起一个，等端口通了再打开页面。

用 pythonw.exe 跑这个文件，所以全程没有控制台窗口。
重复双击只会在浏览器里多开一个标签页，不会起第二个服务（端口被占会报错）。
"""
import ctypes
import io
import json
import os
import signal
import socket
import subprocess
import sys
import time
import webbrowser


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


HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('PORT', '8848'))
URL = 'http://127.0.0.1:%d' % PORT
NOWIN = 0x08000000 if os.name == 'nt' else 0        # CREATE_NO_WINDOW
DETACHED = 0x00000008 if os.name == 'nt' else 0     # 不跟着这个进程一起退出


def alive(timeout=0.3):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex(('127.0.0.1', PORT)) == 0
    finally:
        s.close()


def console_python():
    """把 pythonw.exe 换成 python.exe。

    2026-12-01 实测：服务是 pythonw 起的，它再往下起 python 子进程一律返回
    退出码 5（ACCESS_DENIED），连 `python -c "print(1)"` 都起不来——
    pick.py 因此永远失败，被误判成「题库没题」，一路跑去联网生成。
    换成 python.exe + CREATE_NO_WINDOW：同样看不到窗口，子进程能正常起。
    """
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe'):
        alt = exe[:-len('pythonw.exe')] + 'python.exe'
        if os.path.exists(alt):
            return alt
    return exe


def start():
    """起服务和 worker。日志写到 server.log，出问题时能查。

    worker 必须从这里起、不能由服务来起：实测服务（监听端口的那个进程）
    往下起的子进程，连起二十几次之后一律返回退出码 5（ACCESS_DENIED），
    出片永远卡在「排版画面」那一步。同样的事情从这里起就完全正常
    （独立进程里连着拉起 worker 跑 30 次全成功）。
    所以让两个进程当兄弟，worker 由本脚本启动，服务通过文件跟它通信。
    """
    log = io.open(os.path.join(HERE, 'server.log'), 'a', encoding='utf-8', errors='ignore')
    env = dict(os.environ, NOBROWSER='1')   # 页面由本脚本打开，别让服务再开一个
    # worker 由 launch 直接起，常驻不重启。
    # 两个关键参数：
    #   · 不加 DETACHED。DETACHED_PROCESS 会把进程摘出桌面会话，之后它自己
    #     起「任何」子进程都返回 rc=5（ACCESS_DENIED）。worker 里全是
    #     ffmpeg/Chrome 子进程，加了它出片必挂——这是今晚绕了最久的坑。
    #   · 不加 close_fds。它会关掉继承来的句柄，子进程同样起不来。
    # 也不起守护进程：守护自己起过上百次子进程后也会失效，
    # 每多一层就多一个会坏的环节。worker 真挂了，重开一次图标即可。
    _pyw = console_python()
    if _pyw.lower().endswith('python.exe'):
        _alt = _pyw[:-len('python.exe')] + 'pythonw.exe'
        if os.path.exists(_alt):
            _pyw = _alt
    # worker 用 python.exe（不是 pythonw）起。
    # pythonw 是 GUI 子系统程序，没有标准输入输出句柄；在这种进程里起
    # 子进程会返回 rc=5（ACCESS_DENIED）——实测 worker 里连 `python -c pass`
    # 都起不来，出片必挂在配音合成。python.exe + NOWIN 有隐藏控制台，
    # 子进程正常，也看不到窗口。
    _wlog = io.open(os.path.join(HERE, 'worker.log'), 'a', encoding='utf-8', errors='ignore')
    # 起新 worker 前先清掉可能还活着的旧 worker（比如只有服务被外部结束），
    # 否则会出现两个 worker 抢同一个任务文件。先按 pid 文件杀，再按命令行扫一遍
    # 残留的 pick_worker.py（pid 文件可能被后来的进程覆盖过）。
    try:
        _old_w = int(open(os.path.join(HERE, '_worker_pid.txt')).read().strip())
        if _old_w > 0:
            import ctypes as _ct
            _wh = _ct.windll.kernel32.OpenProcess(0x0001, False, _old_w)
            if _wh:
                _ct.windll.kernel32.TerminateProcess(_wh, 1)
                _ct.windll.kernel32.CloseHandle(_wh)
    except Exception:
        pass
    try:
        _ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') "
               "-and $_.CommandLine -like '*pick_worker.py*' "
               "} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
        subprocess.run(['powershell', '-NoProfile', '-Command', _ps], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=25, creationflags=NOWIN)
    except Exception:
        pass
    subprocess.Popen([console_python(), '-u', 'pick_worker.py'], cwd=HERE, env=env,
                     stdout=_wlog, stderr=subprocess.STDOUT,
                     creationflags=NOWIN)
    subprocess.Popen([console_python(), 'server.py'], cwd=HERE, env=env,
                     stdout=log, stderr=subprocess.STDOUT,
                     creationflags=NOWIN | DETACHED, close_fds=True)


# 出片台要用的第三方包。WorkBuddy 换运行时（升级到 5.12.x 那种）会把
# site-packages 清空，表现就是双击没反应、server.log 里 ModuleNotFoundError。
# 2026-12-01 又遇到一次（edge_tts 没了），所以这里加自检 + 自动补装。
REQUIRED = [('edge_tts', 'edge-tts'), ('imageio_ffmpeg', 'imageio-ffmpeg'),
            ('PIL', 'pillow'), ('opencc', 'opencc-python-reimplemented')]


def missing():
    """返回缺的包（导入名）。"""
    import importlib
    out = []
    for mod, _pkg in REQUIRED:
        try:
            importlib.import_module(mod)
        except Exception:
            out.append(mod)
    return out


def repair():
    """缺什么装什么。pythonw 下没有控制台，输出只能进日志。"""
    log = io.open(os.path.join(HERE, 'server.log'), 'a', encoding='utf-8', errors='ignore')
    pkgs = [pkg for mod, pkg in REQUIRED if mod in missing()]
    if not pkgs:
        return True
    log.write('\n[launch] 缺依赖，自动安装: %s\n' % ', '.join(pkgs))
    log.flush()
    # 两轮：先常规装；还缺就 --force-reinstall。
    # 实测过一种情况：包目录没了但 dist-info 还在，pip 报「already satisfied」
    # 什么也不做，import 照样失败。只有 force-reinstall 能救。
    for extra in ([], ['--force-reinstall']):
        r = subprocess.run([sys.executable, '-m', 'pip', 'install',
                            '--disable-pip-version-check'] + extra + pkgs,
                           cwd=HERE, stdout=log, stderr=subprocess.STDOUT,
                           startupinfo=_hide())
        log.write('[launch] 安装结束%s，返回码 %s\n'
                  % ('（强制重装）' if extra else '', r.returncode))
        log.flush()
        if not missing():
            log.close()
            return True
    log.close()
    return False


def warn(msg):
    try:
        ctypes.windll.user32.MessageBoxW(0, msg, '常识补给站 · 出片台', 0x10)
    except Exception:
        pass


def tail(path, n=8):
    try:
        lines = io.open(path, encoding='utf-8', errors='ignore').read().strip().splitlines()
        return '\n'.join(lines[-n:])
    except Exception:
        return ''


CODE_FILES = ('server.py', 'caption.py', 'opening.py', 'pick.py',
              'make_topic.py', 'make_stems.py', 'ai_client.py', 'ai_options.py',
              'point_dedup.py', 'ledger.py', 'step_wrap.py', 'ui.html',
              'updater.py')


def code_stamp():
    """磁盘上核心代码的最新修改时间。"""
    ts = 0
    for n in CODE_FILES:
        p = os.path.join(HERE, n)
        if os.path.exists(p):
            ts = max(ts, os.path.getmtime(p))
    return ts


def stale():
    """服务在跑，但它加载的代码比磁盘上的旧。

    这是反复踩的坑：改完 py 点图标，端口活着 launch 直接跳过启动，
    用户以为重启了，实际还是旧代码。拿 _boot.json 里记的代码戳比一下。
    """
    try:
        d = json.load(io.open(os.path.join(HERE, '_boot.json'), encoding='utf-8'))
    except Exception:
        return False
    got = d.get('stamp') or 0
    return bool(got) and got < code_stamp() - 1


def idle():
    """没在出片才允许自动重启，别把正在跑的任务掐了。"""
    try:
        d = json.load(io.open(os.path.join(HERE, 'status.json'), encoding='utf-8'))
    except Exception:
        return True
    return (d.get('status') or '') not in ('generating', 'rendering', 'making')


def kill_old():
    """杀掉旧服务进程和旧 worker。

    worker 也要换：它启动时就把 make_topic/pick 这些模块载进内存了，
    只重启服务的话，补题用的还是旧逻辑。
    """
    pids = []
    try:
        d = json.load(io.open(os.path.join(HERE, '_boot.json'), encoding='utf-8'))
        pids.append(int(d.get('pid') or 0))
    except Exception:
        pass
    try:
        pids.append(int(io.open(os.path.join(HERE, '_worker_pid.txt'),
                                encoding='utf-8').read().strip()))
    except Exception:
        pass
    for pid in pids:
        if not pid:
            continue
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
    for _ in range(20):
        if not alive():
            return
        time.sleep(0.15)


def _health_pid():
    try:
        pid = int(open(os.path.join(HERE, '_health_pid.txt')).read().strip())
    except Exception:
        return 0
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return 0
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return pid if (ok and code.value == 259) else 0
    except Exception:
        return 0


def ensure_health():
    """起健康守护（独立进程，只跑一个）：服务没了或卡死，30 秒内自动拉回来。"""
    try:
        path = os.path.join(HERE, 'health.py')
        if not os.path.exists(path) or _health_pid():
            return
        exe = sys.executable
        pw = os.path.join(os.path.dirname(exe), 'pythonw.exe')
        if os.path.exists(pw):
            exe = pw
        subprocess.Popen([exe, path], cwd=HERE, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=DETACHED | 0x00000200)
    except Exception:
        pass


def main():
    open_page = '--no-open' not in sys.argv
    # 先自检运行环境。缺包就补装——不补的话下面起服务会秒崩，
    # 而 pythonw 没有控制台，用户看到的就是「双击没反应」。
    lack = missing()
    if lack:
        if not repair():
            warn('运行环境缺组件，自动补装也没成功。\n\n'
                 '还缺：%s\n\n'
                 '手动修：在 data 目录执行\n'
                 '  python -m pip install -r requirements.txt'
                 % '、'.join(missing()))
            return
    # 端口活着但代码是旧的 → 自动重启，别让用户对着旧代码找「改动没生效」。
    # 正在出片时不动它，等这轮跑完再说。
    if alive() and stale() and idle():
        kill_old()
    if not alive():
        start()
        for _ in range(80):            # 最多等 20 秒
            if alive():
                break
            time.sleep(0.25)
        else:
            err = tail(os.path.join(HERE, 'server.log'))
            warn('服务没起来。\n\n'
                 '最后几行日志：\n%s\n\n'
                 '完整日志：data\\server.log' % (err or '（空）'))
            return
    ensure_health()
    if open_page:
        webbrowser.open(URL)


if __name__ == '__main__':
    main()
