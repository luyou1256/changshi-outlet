# -*- coding: utf-8 -*-
"""截图器（Python 版，替代 node shot.js）。

为什么要重写：出片流程跑在常驻 worker 里，而 worker 起的子进程一律返回
退出码 5（ACCESS_DENIED）——node 起不来，出片永远卡在「截图」这一步。
用 Python 直接接 Chrome 的调试端口，就不需要起 node 了（Chrome 由本模块
用 subprocess 起，从 worker 里起 Chrome 是正常的，它只拦 Python 子进程）。

用法：python shot_py.py <页面文件> <输出目录> [端口]
"""
import base64
import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

CHROME_CANDIDATES = [
    r'C:/Program Files/Google/Chrome/Application/chrome.exe',
    r'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    os.path.expanduser(r'~/AppData/Local/Google/Chrome/Application/chrome.exe'),
    r'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    r'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
]
W, H = 2000, 1200   # 视口要能容纳横版 1920×1080（截的是 .q 的 rect，不是视口）


def _chrome():
    for p in CHROME_CANDIDATES:
        if os.path.exists(p):
            return p
    raise RuntimeError('找不到 Chrome 或 Edge')


def _free_port(start=9500):
    for port in range(start, start + 40):
        with socket.socket() as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                return port
    raise RuntimeError('没有可用端口')


class CDP(object):
    """最小 WebSocket 客户端：够发 CDP 命令就行（不需要第三方库）。"""

    def __init__(self, ws_url):
        u = urllib.parse.urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + ('?' + u.query if u.query else '')
        req = ('GET %s HTTP/1.1\r\nHost: %s:%s\r\nUpgrade: websocket\r\n'
               'Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
               'Sec-WebSocket-Version: 13\r\n\r\n' % (path, u.hostname, u.port, key))
        self.sock.sendall(req.encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            buf += self.sock.recv(4096)
        self._buf = buf.split(b'\r\n\r\n', 1)[1]
        self._id = 0

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError('连接断了')
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_frame(self, text):
        data = text.encode('utf-8')
        mask = os.urandom(4)
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += n.to_bytes(2, 'big')
        else:
            head.append(0x80 | 127)
            head += n.to_bytes(8, 'big')
        head += mask
        self.sock.sendall(bytes(head) + bytes(b ^ mask[i % 4]
                                              for i, b in enumerate(data)))

    def _read_frame(self):
        b1, b2 = self._recv_exact(2)
        op = b1 & 0x0F
        n = b2 & 0x7F
        if n == 126:
            n = int.from_bytes(self._recv_exact(2), 'big')
        elif n == 127:
            n = int.from_bytes(self._recv_exact(8), 'big')
        payload = self._recv_exact(n)
        if op == 0x8:
            raise RuntimeError('对端关闭')
        if op == 0x9:                       # ping，回 pong
            mask = os.urandom(4)
            self.sock.sendall(bytes([0x8A, 0x80 | len(payload)]) + mask
                              + bytes(x ^ mask[i % 4] for i, x in enumerate(payload)))
            return self._read_frame()
        return payload.decode('utf-8', 'ignore')

    def call(self, method, params=None):
        self._id += 1
        mid = self._id
        self._send_frame(json.dumps({'id': mid, 'method': method,
                                     'params': params or {}}))
        while True:
            msg = json.loads(self._read_frame())
            if msg.get('id') == mid:
                if msg.get('error'):
                    raise RuntimeError('%s: %s' % (method, msg['error'].get('message')))
                return msg.get('result') or {}


def _target(port, tries=60):
    """等 Chrome 的调试端口起来，并开一个新标签页拿它的 ws 地址。"""
    for _ in range(tries):
        try:
            r = urllib.request.urlopen(
                'http://127.0.0.1:%d/json/new?about:blank' % port, timeout=3)
            d = json.loads(r.read().decode('utf-8'))
            if d.get('webSocketDebuggerUrl'):
                return d['webSocketDebuggerUrl']
        except Exception:
            pass
        try:
            r = urllib.request.urlopen('http://127.0.0.1:%d/json/list' % port, timeout=3)
            for t in json.loads(r.read().decode('utf-8')):
                if t.get('type') == 'page' and t.get('webSocketDebuggerUrl'):
                    return t['webSocketDebuggerUrl']
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError('Chrome 调试端口没起来')


JS_RECTS = """(() => {
  const cards = [...document.querySelectorAll('.q')];
  cards.forEach(c => { c.style.zoom = '1'; });
  window.scrollTo(0, 0);
  return cards.map(c => {
    const b = c.getBoundingClientRect();
    return { x: Math.round(b.x), y: Math.round(b.y + window.scrollY),
             w: Math.round(b.width), h: Math.round(b.height) };
  });
})()"""


def main():
    if len(sys.argv) < 3:
        print('用法: python shot_py.py <页面文件> <输出目录> [端口]')
        return 2
    page, out = sys.argv[1], sys.argv[2]
    port = int(sys.argv[3]) if len(sys.argv) > 3 else _free_port()
    page_path = os.path.abspath(page)
    os.makedirs(out, exist_ok=True)

    exe = _chrome()
    profile = os.path.join(os.environ.get('TEMP', '.'), 'shot-profile-%d' % port)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    # 独立进程组：结束时能一次带走整棵 Chrome 进程树
    if os.name == 'nt':
        flags |= 0x00000200          # CREATE_NEW_PROCESS_GROUP
    # Job Object 要在 Chrome 起来之前建好，起来后立刻塞进去
    job = _make_job()
    chrome = subprocess.Popen(
        [exe, '--headless=new', '--remote-debugging-port=%d' % port,
         '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check',
         '--disable-gpu', '--hide-scrollbars', '--window-size=%d,%d' % (W, H),
         '--allow-file-access-from-files', 'about:blank'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    _put_in_job(job, chrome.pid)
    chrome_ok = False
    try:
        ws = _target(port)
        cdp = CDP(ws)
        cdp.call('Page.enable')
        cdp.call('Runtime.enable')
        cdp.call('Emulation.setDeviceMetricsOverride',
                 {'width': W, 'height': H, 'deviceScaleFactor': 1, 'mobile': False})
        cdp.call('Page.navigate',
                 {'url': 'file:///' + page_path.replace('\\', '/')})
        time.sleep(1.5)
        probe = cdp.call('Runtime.evaluate',
                         {'returnByValue': True, 'expression': JS_RECTS})
        rects = (probe.get('result') or {}).get('value') or []
        if not rects:
            print('页面里没有 .q 元素')
            return 1
        for i, r in enumerate(rects, 1):
            shot = cdp.call('Page.captureScreenshot', {
                'format': 'png', 'captureBeyondViewport': True,
                'clip': {'x': r['x'], 'y': r['y'], 'width': r['w'],
                         'height': r['h'], 'scale': 1}})
            with io.open(os.path.join(out, 'q-%d.png' % i), 'wb') as f:
                f.write(base64.b64decode(shot['data']))
            print('[frame] q-%d.png' % i)
        print('[done] %d 帧' % len(rects))
        return 0
    finally:
        # 先关 Job：内核会把这一组进程全部终结，一个不漏
        _kill_job(job)
        # 再兜一层（Job 建不出来时靠它）
        _kill_tree(chrome)
        # 等它真死透再往下走，不然返回后立刻起 ffmpeg 会撞上还没退的进程
        for _ in range(40):
            if not _chrome_left(job, chrome.pid):
                break
            time.sleep(0.15)
        _close_job(job)


def _chrome_left(job, pid):
    """这次起的 headless Chrome（连同它的子孙）还有活的吗。

    2026-12-22 修：原来是 tasklist 看进程表里有没有「任何 chrome.exe」。
    用户自己开着 Chrome 浏览器时它永远返回 True → 收尾循环白跑 40 遍、
    连拉四十来个 tasklist。这种高频拉子进程会被电脑管家拦下，之后本进程
    再起 ffmpeg 一律 rc=5，出片卡死在配音合成（12-22 00:42 起的几次失败）。
    现在只认我们自己这个 Job / 这个 pid：全程不起子进程，也不受用户浏览器影响。
    """
    if _job_active(job) > 0:
        return True
    return _alive(pid)


def _job_active(job):
    """Job 里还活着的进程数；查不了返回 -1。"""
    if not job or os.name != 'nt':
        return -1
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        q = k.QueryInformationJobObject
        q.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                      wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        q.restype = wintypes.BOOL

        class ACCT(ctypes.Structure):
            _fields_ = [('TotalUserTime', ctypes.c_int64),
                        ('TotalKernelTime', ctypes.c_int64),
                        ('ThisPeriodTotalUserTime', ctypes.c_int64),
                        ('ThisPeriodTotalKernelTime', ctypes.c_int64),
                        ('TotalPageFaultCount', wintypes.DWORD),
                        ('TotalProcesses', wintypes.DWORD),
                        ('ActiveProcesses', wintypes.DWORD),
                        ('TotalTerminatedProcesses', wintypes.DWORD)]
        info = ACCT()
        ok = q(job, 1, ctypes.byref(info), ctypes.sizeof(info), None)   # 1=BasicAccounting
        return int(info.ActiveProcesses) if ok else -1
    except Exception:
        return -1


def _alive(pid):
    """pid 还活着吗（纯 API，不起子进程）。"""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))      # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)):
                return False
            return code.value == 259                    # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    except Exception:
        return False


def _make_job():
    """建一个 Job Object，把 Chrome 放进去。

    为什么用 Job：Chrome 一启动就是十几个进程，而且子进程会再生孩子，
    按 pid 树逐个杀经常漏（实测每轮留 14~19 个孤儿，攒几轮之后整台机器
    再起子进程就 rc=5）。Job Object 由内核维护归属，CloseHandle 一次全带走，
    不会漏。Windows 8 以后还支持嵌套 Job，JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    让 Job 句柄一关就杀光。
    """
    if os.name != 'nt':
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [('ReadOperationCount', ctypes.c_ulonglong),
                        ('WriteOperationCount', ctypes.c_ulonglong),
                        ('OtherOperationCount', ctypes.c_ulonglong),
                        ('ReadTransferCount', ctypes.c_ulonglong),
                        ('WriteTransferCount', ctypes.c_ulonglong),
                        ('OtherTransferCount', ctypes.c_ulonglong)]

        class BASIC(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64),
                        ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD),
                        ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t),
                        ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t),
                        ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', BASIC),
                        ('IoInfo', IO_COUNTERS),
                        ('ProcessMemoryLimit', ctypes.c_size_t),
                        ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t),
                        ('PeakJobMemoryUsed', ctypes.c_size_t)]

        create = k.CreateJobObjectW
        create.restype = wintypes.HANDLE
        create.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        job = create(None, None)
        if not job:
            return None
        info = EXT()
        info.BasicLimitInformation.LimitFlags = 0x2000   # KILL_ON_JOB_CLOSE
        k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info),
                                  ctypes.sizeof(info))
        return job
    except Exception:
        return None


def _put_in_job(job, pid):
    if not job:
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x0100 | 0x0001, False, pid)   # SET_QUOTA | TERMINATE
        if h:
            k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(h))
            k.CloseHandle(ctypes.c_void_p(h))
    except Exception:
        pass


def _kill_job(job):
    """终结 Job 里所有进程。句柄先留着（等确认死透再 _close_job）。"""
    if not job:
        return
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        t = k.TerminateJobObject
        t.argtypes = [wintypes.HANDLE, ctypes.c_uint]
        t.restype = wintypes.BOOL
        t(job, 1)
    except Exception:
        pass


def _close_job(job):
    if not job:
        return
    try:
        import ctypes
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(job))
    except Exception:
        pass


def _kill_tree(p):
    """杀掉 Chrome 和它的所有子孙进程。

    只 kill 主进程会留下十几个孤儿（渲染/GPU/工具进程），它们一直占着进程配额。
    Job Object 优先（最彻底），没有就用 pid 树兜底。
    """
    for v in _descendants(p.pid):
        _terminate(v)
    try:
        p.kill()
    except Exception:
        pass


def _descendants(root):
    """{pid: ppid} 里找出 root 的所有后代（含自身），深度优先。"""
    table = _parent_table()
    kids = {}
    for pid, ppid in table.items():
        kids.setdefault(ppid, []).append(pid)
    out, stack, seen = [], [root], set()
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        out.append(cur)
        stack.extend(kids.get(cur, []))
    return out


def _parent_table():
    """{pid: ppid}。ctypes 调 CreateToolhelp32Snapshot。"""
    table = {}
    if os.name != 'nt':
        return table
    try:
        import ctypes
        from ctypes import wintypes
        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD),
                        ('cntUsage', wintypes.DWORD),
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
        if snap == -1:
            return table
        e = PROCESSENTRY32()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32)
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            table[int(e.th32ProcessID)] = int(e.th32ParentProcessID)
            ok = k.Process32Next(snap, ctypes.byref(e))
        k.CloseHandle(snap)
    except Exception:
        pass
    return table


def _terminate(pid):
    if os.name != 'nt':
        return
    try:
        import ctypes
        PROCESS_TERMINATE = 0x0001
        k = ctypes.windll.kernel32
        h = k.OpenProcess(PROCESS_TERMINATE, False, pid)
        if h:
            k.TerminateProcess(h, 1)
            k.CloseHandle(h)
    except Exception:
        pass


def _no_window():
    if os.name != 'nt':
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    return si


if __name__ == '__main__':
    sys.exit(main())
