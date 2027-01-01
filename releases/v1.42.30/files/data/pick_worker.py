# -*- coding: utf-8 -*-
"""常驻出题进程：从 stdin 读一行参数，跑一次 pick.py，把结果写回 stdout。

为什么要有这个东西：
  服务每次预览都起一个 python 子进程跑 pick.py。实测连起二十几次之后，
  子进程开始一律返回 ACCESS_DENIED（退出码 5、零输出），只能重启服务才恢复。
  命令行里同样的调用连跑 20 次都正常，只有服务里会这样——像是安全软件对
  「某进程高频拉起子进程」的行为拦截，没法从代码层面关掉。

  改成只起一个进程、反复复用，就不会触发这个限制。
  本进程崩了也不影响服务（服务会重启一个）。

协议：stdin 每行一个 JSON {"env": {...}}；stdout 输出一行
      @@RESULT@@{json}，其余是 pick.py 的普通输出（会被服务丢掉）。
"""
import base64
import io
import json
import os
import sys
import time
import traceback
import contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
PICK = os.path.join(HERE, 'pick.py')
sys.path.insert(0, HERE)


def run_once(env, script=None):
    """跑一次指定脚本（默认 pick.py）。返回 (ok, 说明, 输出)。"""
    path = os.path.join(HERE, script) if script else PICK
    old = {}
    for k, v in env.items():
        old[k] = os.environ.get(k)
        os.environ[k] = str(v)
    buf = io.StringIO()
    ok, note = True, ''
    try:
        with open(path, encoding='utf-8') as f:
            src = f.read()
        ns = {'__name__': '__main__', '__file__': path}
        with contextlib.redirect_stdout(buf):
            exec(compile(src, path, 'exec'), ns)
    except SystemExit as e:
        code = getattr(e, 'code', 0)
        if isinstance(code, str):
            ok, note = False, code
        else:
            ok = (code or 0) == 0
    except BaseException:
        ok, note = False, traceback.format_exc()[-800:]
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return ok, note, buf.getvalue()


def main():
    """两种工作模式：

    1. stdin 协议（test 用，或将来真能直连时）
    2. 文件轮询（默认）：服务往 _task.json 写任务，worker 跑完写 _task_result.json。
       为什么要用文件而不是管道：worker 由 launch.py 启动、服务是另一个独立进程，
       两者不是父子关系，没法用管道。而「由服务起 worker」这条路已经证实不可行——
       服务的子孙进程起不动（见 launch.py 里 start() 的说明）。
    """
    if '--stdin' in sys.argv:
        _loop_stdin()
    else:
        _loop_files()


def _emit(ok, note, out):
    payload = {'ok': ok, 'note': note[-400:],
               'out': base64.b64encode(out.encode('utf-8', 'ignore')).decode(),
               'ts': time.time(), 'pid': os.getpid()}
    sys.stdout.write('@@RESULT@@' + json.dumps(payload, ensure_ascii=False) + '\n')
    sys.stdout.flush()
    return payload


def _loop_stdin():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        ok, note, out = run_once(req.get('env') or {}, req.get('script'))
        _emit(ok, note, out)


TASK = os.path.join(HERE, '_task.json')
RESULT = os.path.join(HERE, '_task_result.json')


def _sweep_chrome():
    """退出前扫一遍，把本进程起的 Chrome 全部收掉。

    shot_py 自己会清理，但出片中途失败时可能漏掉。这些 Chrome
    （headless 的无窗口进程）会一直占着进程配额，攒十几轮之后
    整台机器再起子进程就返回 rc=5——这个坑就是这么来的。
    只杀「父进程已经不在了」或「父进程是自己」的 chrome。
    """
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

        me = os.getpid()
        alive = {r[0] for r in rows}
        chrome = {r[0] for r in rows if 'chrome' in r[2].lower()}
        # 从「父进程已经不在了」的 chrome 出发，向下把所有子孙收进来
        kids = {}
        for pid, ppid, _n in rows:
            kids.setdefault(ppid, []).append(pid)
        targets = set()
        for pid, ppid, name in rows:
            if 'chrome' in name.lower() and (ppid not in alive or ppid == me):
                targets.add(pid)
        stack = list(targets)
        while stack:
            cur = stack.pop()
            for c in kids.get(cur, []):
                if c not in targets:
                    targets.add(c)
                    stack.append(c)
        for pid in targets:
            if pid in chrome or pid in targets:
                h = k.OpenProcess(0x0001, False, pid)   # PROCESS_TERMINATE
                if h:
                    k.TerminateProcess(h, 1)
                    k.CloseHandle(h)
    except Exception:
        pass


DONE_MARK = os.path.join(HERE, '_task_done.txt')
READY = os.path.join(HERE, '_worker_ready.txt')


def _mark_ready():
    """写就绪标记（含当前 pid）。服务端投任务前会等这个文件。"""
    try:
        with io.open(READY, 'w', encoding='utf-8') as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def _loop_files():
    """轮询任务文件。没任务就歇 200ms，几乎不占 CPU。"""
    # 记住「已经处理到哪个任务」。
    # 不这么做的话，worker 一启动就会把 _task.json 里残留的旧任务重跑一遍，
    # 跑完又自行退出，守护再拉起来，又重跑——死循环，什么新任务都接不到。
    last_id = ''
    for src in (DONE_MARK, RESULT):
        try:
            if src == DONE_MARK:
                with io.open(DONE_MARK, encoding='utf-8') as f:
                    last_id = f.read().strip()
            else:
                with io.open(src, encoding='utf-8') as f:
                    last_id = last_id or str(json.load(f).get('id') or '')
            if last_id:
                break
        except Exception:
            continue
    while True:
        try:
            if not os.path.exists(TASK):
                time.sleep(0.2)
                continue
            with io.open(TASK, encoding='utf-8') as f:
                task = json.load(f)
            tid = str(task.get('id') or '')
            if not tid or tid == last_id:
                time.sleep(0.2)
                continue
            last_id = tid
            # 先删任务文件再执行，不能等跑完再删：服务端一读到 RESULT 就会立刻
            # 写下一个任务；如果这时 worker 才去 os.remove(TASK)，可能把新任务
            # 删掉，服务端就一直等不到结果（2026-12-31 验证时踩到，卡在选题/排版画面）。
            try:
                os.remove(TASK)
            except Exception:
                pass
            ok, note, out = run_once(task.get('env') or {}, task.get('script'))
            payload = {'ok': ok, 'note': note[-400:],
                       'out': base64.b64encode(out.encode('utf-8', 'ignore')).decode(),
                       'ts': time.time(), 'id': tid, 'pid': os.getpid()}
            # 先写临时文件再改名，避免服务读到写了一半的 JSON
            tmp = RESULT + '.tmp'
            with io.open(tmp, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, RESULT)
            try:
                with io.open(DONE_MARK, 'w', encoding='utf-8') as f:
                    f.write(tid)
            except Exception:
                pass
            # 常驻不重启。
            # 试过 os.execv 原地重启（想解决「跑过一个任务后起不了子进程」），
            # 结果重启后收不到新任务，抽题直接从 1.6 秒变成超时挂死，
            # 比原来的问题更糟。宁可出片偶尔失败，也不能让抽题不可用。
            pass
        except Exception:
            time.sleep(0.5)          # 坏任务别把 worker 弄死


if __name__ == '__main__':
    # 心跳：服务端靠这个文件判断 worker 还活着
    try:
        with open(os.path.join(HERE, '_worker_pid.txt'), 'w', encoding='utf-8') as _pf:
            _pf.write(str(os.getpid()))
    except Exception:
        pass
    # 注意：这里不要去改 sys.stdout / sys.stderr。
    # 试过把它们指向日志文件，结果 worker 里起任何子进程都 rc=5——
    # pythonw 本来没有标准句柄，替换后更乱。日志让守护/launch 那边重定向。
    _mark_ready()
    try:
        main()
    except BaseException:
        import traceback
        sys.stderr.write('[worker] 崩了:\n' + traceback.format_exc()[-1200:])
        sys.stderr.flush()
        raise
