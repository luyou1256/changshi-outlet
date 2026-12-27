# -*- coding: utf-8 -*-
"""出题进程的守护：拉起 worker，退了就再拉一个。

为什么要独立守护：worker 跑完一轮出片就自行退出（它起过 Chrome 之后
再起 ffmpeg 会一律返回 rc=5，换新进程立刻恢复）。而服务那边不能起进程
（同样会被拦），所以「谁来拉新的」只能交给这个独立的小脚本。

用法：pythonw worker_daemon.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
DETACHED = 0x00000008 if os.name == 'nt' else 0


def py_exe():
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe'):
        return exe
    alt = exe[:-len('python.exe')] + 'pythonw.exe'
    return alt if os.path.exists(alt) else exe


REBOOT = os.path.join(HERE, '_worker_reboot.txt')


def _kill_pid(pid):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid)
        if h:
            ctypes.windll.kernel32.TerminateProcess(h, 0)
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        pass


def main():
    log = open(os.path.join(HERE, 'worker.log'), 'a', encoding='utf-8', errors='ignore')
    fail = 0                    # 连续失败次数，用于退避
    while True:
        started = time.time()
        try:
            # 不用 close_fds=True：它会关掉 worker 继承来的所有句柄，
            # worker 之后再起子进程时拿不到必要的标准句柄，一律返回 rc=5
            # （实测连 python -c pass 都起不来）。
            p = subprocess.Popen([py_exe(), '-u', 'pick_worker.py'], cwd=HERE,
                                 creationflags=NOWIN)
            log.write('[daemon] worker 启动 pid=%s\n' % p.pid)
            log.flush()
            if os.path.exists(REBOOT):
                try:
                    os.remove(REBOOT)
                except Exception:
                    pass
            while p.poll() is None:
                if os.path.exists(REBOOT):
                    log.write('[daemon] 收到重启请求，杀掉 pid=%s\n' % p.pid)
                    log.flush()
                    _kill_pid(p.pid)
                    try:
                        os.remove(REBOOT)
                    except Exception:
                        pass
                    break
                time.sleep(0.3)
            p.wait()
            lived = time.time() - started
            log.write('[daemon] worker 退出 code=%s（活了 %.1fs）\n'
                      % (p.returncode, lived))
            log.flush()
            _sweep_orphan_chrome()
            # 活不到 5 秒 = 起不来，退避，别疯狂重启刷日志刷进程
            fail = 0 if lived > 5 else fail + 1
        except Exception as e:
            log.write('[daemon] 异常 %s\n' % e)
            log.flush()
            fail += 1
        wait = min(30, 1 + fail * 2) if fail else 1
        time.sleep(wait)


def _sweep_orphan_chrome():
    """杀掉父进程已不存在的 chrome 进程（含它们的子孙）。"""
    try:
        import ctypes
        from ctypes import wintypes
        TH32CS_SNAPPROCESS = 0x00000002

        class PE(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                        ('th32ProcessID', wintypes.DWORD),
                        ('th32DefaultHeapID', ctypes.POINTER(ctypes.c_ulong)),
                        ('th32ModuleID', wintypes.DWORD),
                        ('cntThreads', wintypes.DWORD),
                        ('th32ParentProcessID', wintypes.DWORD),
                        ('pcPriClassBase', ctypes.c_long),
                        ('dwFlags', wintypes.DWORD),
                        ('szExeFile', ctypes.c_char * 260)]
        k = ctypes.windll.kernel32
        snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        rows = []
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            rows.append((e.th32ProcessID, e.th32ParentProcessID,
                         e.szExeFile.decode('utf-8', 'ignore')))
            ok = k.Process32Next(snap, ctypes.byref(e))
        k.CloseHandle(snap)
        alive = {r[0] for r in rows}
        kids = {}
        for pid, ppid, _n in rows:
            kids.setdefault(ppid, []).append(pid)
        targets = set()
        for pid, ppid, name in rows:
            # 只认 headless 的孤儿：父进程没了才动，别影响用户自己的浏览器
            if 'chrome' in name.lower() and ppid not in alive:
                targets.add(pid)
        stack = list(targets)
        while stack:
            cur = stack.pop()
            for c in kids.get(cur, []):
                if c not in targets:
                    targets.add(c)
                    stack.append(c)
        for pid in targets:
            h = k.OpenProcess(0x0001, False, pid)
            if h:
                k.TerminateProcess(h, 1)
                k.CloseHandle(h)
    except Exception:
        pass


if __name__ == '__main__':
    main()
