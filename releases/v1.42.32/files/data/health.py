# -*- coding: utf-8 -*-
"""服务健康守护（独立小进程，launch.py 负责拉起，只跑一个）。

为什么要它：2027-01-01 一晚出现三次「页面打不开」，其中两次服务进程直接没了、
日志里没有任何报错（不是代码崩的，是被外部静默结束）；服务没了之后没人拉，
只能等用户手动点桌面图标。这个守护每 10 秒探一次 /update-ping：
  - 连不上（进程没了/端口没监听）→ 连续 3 次就重新跑 launch.py --no-open
  - 端口在但 HTTP 不回（卡死）→ 连续 3 次就把旧服务/worker 结束掉再拉起
状态变化写 data/health.log，平时不刷日志。
停服务做维护时，先结束 _health_pid.txt 里的进程，否则 30 秒内会被它拉回来。
"""
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PORT = int(os.environ.get('PORT', '8848'))
PIDFILE = os.path.join(HERE, '_health_pid.txt')
LOGFILE = os.path.join(HERE, 'health.log')
CHECK_EVERY = 10
FAIL_LIMIT = 3


def log(msg):
    try:
        with open(LOGFILE, 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception:
        pass


def pid_alive(pid):
    try:
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))     # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259           # STILL_ACTIVE
    except Exception:
        return False


def already_running():
    try:
        pid = int(open(PIDFILE).read().strip())
        return pid != os.getpid() and pid_alive(pid)
    except Exception:
        return False


def tcp_alive(timeout=1.5):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex(('127.0.0.1', PORT)) == 0
    finally:
        s.close()


def http_ok(timeout=6):
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request('http://127.0.0.1:%d/update-ping' % PORT)
        with op.open(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _term(pid):
    try:
        pid = int(pid)
        if pid <= 0 or pid == os.getpid():
            return
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x0001, False, pid)
        if h:
            k.TerminateProcess(h, 1)
            k.CloseHandle(h)
    except Exception:
        pass


def _kill_old():
    try:
        d = json.load(open(os.path.join(HERE, '_boot.json'), encoding='utf-8'))
        _term(d.get('pid') or 0)
    except Exception:
        pass
    # worker 不只看 _worker_pid.txt：万一路径里的 pid 被覆盖过，可能还留着别的
    # pick_worker.py 进程。按命令行把本项目残留的 pick_worker 一起清掉。
    try:
        ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') "
              "-and $_.CommandLine -like '*pick_worker.py*' "
              "-and $_.ProcessId -ne %d } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force "
              "-ErrorAction SilentlyContinue }" % os.getpid())
        subprocess.run(['powershell', '-NoProfile', '-Command', ps], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=25,
                       creationflags=0x08000000)   # CREATE_NO_WINDOW
    except Exception:
        pass
    try:
        _term(int(open(os.path.join(HERE, '_worker_pid.txt')).read().strip()))
    except Exception:
        pass


def spawn_launch():
    exe = sys.executable
    pw = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    if os.path.exists(pw):
        exe = pw
    args = [exe, os.path.join(HERE, 'launch.py'), '--no-open']
    for flags in (0x00000008 | 0x00000200 | 0x01000000, 0x00000008 | 0x00000200):
        try:
            subprocess.Popen(args, cwd=ROOT, close_fds=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
            return True
        except OSError:
            continue
    return False


def main():
    if already_running():
        return
    try:
        with open(PIDFILE, 'w') as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    log('daemon start pid=%d' % os.getpid())
    fails = 0
    while True:
        time.sleep(CHECK_EVERY)
        if http_ok():
            fails = 0
            continue
        fails += 1
        alive = tcp_alive()
        log('check failed %d/%d tcp_alive=%s' % (fails, FAIL_LIMIT, alive))
        if fails < FAIL_LIMIT:
            continue
        fails = 0
        if alive:
            log('port up but no HTTP -> kill old server/worker, relaunch')
        else:
            log('port down -> kill leftover worker, relaunch')
        # 不管哪种情况都要清掉旧的 worker：只死服务时旧 worker 还活着，
        # 直接再起一套会变成两个 worker 抢同一个任务文件。
        _kill_old()
        time.sleep(1.0)
        ok = spawn_launch()
        log('relaunch spawned=%s' % ok)
        time.sleep(15)
        log('after relaunch http_ok=%s tcp_alive=%s' % (http_ok(), tcp_alive()))


if __name__ == '__main__':
    main()
