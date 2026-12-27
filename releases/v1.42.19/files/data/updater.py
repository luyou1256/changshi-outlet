# -*- coding: utf-8 -*-
"""在线更新：从公开的 GitHub 更新仓库拉新版文件（2026-12-27）。

更新仓库（只有清单和文件，不是完整项目）：
    latest.json   版本清单：版本号 + 每个文件的 sha256 + 仓库里的存放路径
    files/<项目相对路径>      文本文件原文
    files/<项目相对路径>.b64  二进制文件（base64 文本）

客户端规则：
  - 只覆盖清单里列出的文件（白名单）；受保护的本机状态文件（settings.json、
    ai-config.json、history.json、episode-ledger.jsonl、_out_seq.txt 等）即使
    出现在清单里也拒绝写；只加/改，不删任何本地文件。
  - 每个文件校验 sha256，不合就中止，全部通过才落盘（下载阶段不改任何东西）。
  - 旧文件先备份到 data/_update_backup/<上一版文件相对路径>，再覆盖。
  - 多线路：GitHub raw → gh-proxy 镜像 → jsDelivr CDN，任一可用就行；
    上次成功的线路下次优先。直连和系统代理两条路都会试。
  - 更新完把 data/VERSION 写成清单版本号，由调用方重启服务。
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

OWNER = 'luyou1256'
REPO = 'changshi-outlet'
BRANCH = 'main'
UA = 'changshi-outlet-updater/1.0'

# 镜像顺序：GitHub 直连优先；国内访问不了时 gh-proxy 镜像很快，jsDelivr 垫底
def _ref_bases(ref):
    return [
        'https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://gh-proxy.org/https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://gh-proxy.com/https://raw.githubusercontent.com/%s/%s/%s/' % (OWNER, REPO, ref),
        'https://cdn.jsdelivr.net/gh/%s/%s@%s/' % (OWNER, REPO, ref),
        'https://fastly.jsdelivr.net/gh/%s/%s@%s/' % (OWNER, REPO, ref),
    ]


DEFAULT_BASES = _ref_bases(BRANCH)

# 永远不让更新碰的本机文件（相对根目录）
PROTECTED_EXACT = {
    'data/settings.json', 'data/ai-config.json', 'data/history.json',
    'data/episode-ledger.jsonl', 'data/_out_seq.txt', 'data/episode.json',
    'data/status.json', 'data/bank-fix.json', 'data/pending-edits.json',
    'data/taste-log.jsonl', 'data/taste-rules.json', 'data/bg.json',
    'data/ai-usage.jsonl', 'data/_boot.json', 'data/_task.json',
    'data/_task_result.json', 'data/_worker_pid.txt', 'data/_worker_ready.txt',
    'data/_make_status.json', 'data/_last_error.txt', 'data/_preview_fail.txt',
    'data/_topic_scope.json', 'data/_avoid.json', 'data/_pickdir.txt',
    'data/_ledger_pending.json', 'data/ai-fill-status.json',
    'data/ai-check-status.json', 'data/ai_cost.json', 'data/_topic_alias.json',
    'data/VERSION',
}
PROTECTED_PREFIXES = (
    'runtime/', 'build/', 'frames/', 'dist/', '.git/', '.workbuddy/',
    'data/xcz/', 'data/ext/', 'data/jk/', 'data/bg/',
    'data/__pycache__/', 'data/_update_backup/',
)

_pref = {'base': ''}
_cache = {'ts': 0.0, 'data': None}
_cache_lock = threading.Lock()

# 与 launch.py 的 CODE_FILES 保持一致：这些文件改了才需要重启服务
# updater.py 自己也在内：更新器被换掉后得重启服务，新代码才会加载
RESTART_FILES = ('server.py', 'caption.py', 'opening.py', 'pick.py',
                 'make_topic.py', 'make_stems.py', 'ai_client.py', 'ai_options.py',
                 'point_dedup.py', 'ledger.py', 'step_wrap.py', 'ui.html',
                 'updater.py')


def bases_of(bases=None, ref=None):
    if bases is not None:
        return [b if b.endswith('/') else b + '/' for b in bases]
    env = (os.environ.get('CHANGSHI_UPDATE_BASE') or '').strip()
    if env:
        return [b if b.endswith('/') else b + '/' for b in env.split(',') if b.strip()]
    if ref and ref != BRANCH:
        return _ref_bases(ref)
    return list(DEFAULT_BASES)


def _openers():
    """先走系统代理（注册表/环境），再直连。两条都试，谁通用谁。"""
    ops = []
    try:
        ops.append(('系统代理', urllib.request.build_opener()))
    except Exception:
        pass
    ops.append(('直连', urllib.request.build_opener(urllib.request.ProxyHandler({}))))
    return ops


def _fetch(rel, bases=None, timeout=20.0, max_bytes=40 * 1024 * 1024):
    bases = bases_of(bases)
    deadline = time.time() + timeout
    pref = _pref.get('base') or ''
    ordered = sorted(bases, key=lambda b: 0 if b == pref else 1)
    opers = _openers()
    errs = []
    for base in ordered:
        host = base.split('/')[2] if '//' in base else base[:20]
        for oname, op in opers:
            left = deadline - time.time()
            if left < 0.4:
                break
            # 文件名可能带中文（如 README-部署.md），URL 里必须百分号编码，
            # 否则 urllib 在 ASCII 编码这一步就抛 UnicodeEncodeError（2026-12-27 实测踩到）
            _path, _sep, _query = rel.partition('?')
            url = base + urllib.parse.quote(_path, safe='/') + (_sep + _query if _sep else '')
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA})
                with op.open(req, timeout=min(5.0, left)) as r:
                    data = r.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise RuntimeError('文件过大')
                _pref['base'] = base
                return data
            except Exception as e:
                errs.append('%s/%s:%s' % (host, oname, type(e).__name__))
    raise RuntimeError('更新线路全部失败（%s）' % '; '.join(errs[:5]))


def _vt(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or '')) or (0,)


def current_version():
    try:
        return io.open(os.path.join(HERE, 'VERSION'), encoding='utf-8').read().strip()
    except Exception:
        return '0'


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _head_sha(timeout=7.0):
    """main 分支最新 commit 的 sha（走 GitHub API；失败回空串）。

    raw / gh-proxy / jsDelivr 对 `main/latest.json` 有几分钟缓存，刚发版时会读到
    旧清单；带上 commit sha 的 raw 地址是唯一的，不会命中旧缓存。
    """
    url = 'https://api.github.com/repos/%s/%s/commits/main' % (OWNER, REPO)
    for _oname, op in _openers():
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Accept': 'application/vnd.github+json'})
            with op.open(req, timeout=timeout) as r:
                d = json.loads(r.read(200000).decode('utf-8', 'ignore'))
            sha = str(d.get('sha') or '')
            if re.fullmatch(r'[0-9a-f]{40}', sha):
                return sha
        except Exception:
            continue
    return ''


def fetch_manifest(bases=None, use_cache=False, force_net=False):
    if use_cache and not force_net:
        with _cache_lock:
            if _cache['data'] and time.time() - _cache['ts'] < 300:
                return _cache['data']
    raw = None
    env = (os.environ.get('CHANGSHI_UPDATE_BASE') or '').strip()
    if bases is None and not env:
        sha = _head_sha()
        if sha:
            try:
                raw = _fetch('latest.json?t=%d' % int(time.time()),
                             bases=_ref_bases(sha), timeout=12.0, max_bytes=4 * 1024 * 1024)
            except Exception:
                raw = None
    if raw is None:
        # 带时间戳再试普通线路（拿不到 commit sha 时的兜底，可能最多旧几分钟）
        raw = _fetch('latest.json?t=%d' % int(time.time()), bases=bases,
                     timeout=12.0, max_bytes=4 * 1024 * 1024)
    man = json.loads(raw.decode('utf-8'))
    if not isinstance(man, dict) or not man.get('version') or not isinstance(man.get('files'), dict):
        raise RuntimeError('版本清单格式不对')
    with _cache_lock:
        _cache['ts'] = time.time()
        _cache['data'] = man
    return man


def check(force=False, bases=None):
    cur = current_version()
    try:
        man = fetch_manifest(bases=bases, use_cache=not force, force_net=force)
    except Exception as e:
        return {'ok': False, 'current': cur, 'msg': '检查更新失败：%s' % str(e)[:140]}
    latest = str(man.get('version') or '')
    return {
        'ok': True, 'current': cur, 'latest': latest,
        'has_update': _vt(latest) > _vt(cur),
        'released': man.get('released') or '',
        'notes': man.get('notes') or '',
        'files': len(man.get('files') or {}),
    }


def _busy():
    try:
        st = json.load(open(os.path.join(HERE, 'status.json'), encoding='utf-8'))
        return st.get('status') == 'running' and time.time() - st.get('ts', 0) < 600
    except Exception:
        return False


def _safe_rel(rel):
    if not rel or not isinstance(rel, str):
        return False
    if '\\' in rel or ':' in rel or rel.startswith('/') or rel.endswith('/'):
        return False
    parts = rel.split('/')
    if any(p in ('', '.', '..') for p in parts):
        return False
    if rel in PROTECTED_EXACT or rel.startswith(PROTECTED_PREFIXES):
        return False
    base = parts[-1]
    if base.endswith(('.pyc', '.pyo', '.log', '.tmp', '.updtmp')):
        return False
    if '.bak' in base:
        return False
    return True


def apply(bases=None, expected=''):
    """下载并覆盖新版文件。返回 {ok, msg?, version?, files?, count?, restart?}。"""
    cur = current_version()
    try:
        man = fetch_manifest(bases=bases, force_net=True)
    except Exception as e:
        return {'ok': False, 'msg': '连接更新服务器失败：%s' % str(e)[:140]}
    latest = str(man.get('version') or '')
    if _vt(latest) <= _vt(cur):
        return {'ok': False, 'msg': '当前已是最新版本（v%s）' % cur}
    if _busy():
        return {'ok': False, 'msg': '正在生成视频，等这一轮结束再更新'}
    files = man.get('files') or {}
    todo = []
    try:
        for rel, meta in files.items():
            if not _safe_rel(rel):
                raise RuntimeError('清单里有不允许改写的路径：%s' % rel)
            if not isinstance(meta, dict) or not meta.get('sha256'):
                raise RuntimeError('清单条目缺 sha256：%s' % rel)
            local = os.path.join(ROOT, rel.replace('/', os.sep))
            want = str(meta.get('sha256')).lower()
            if os.path.isfile(local) and _sha256_file(local) == want:
                continue
            enc = meta.get('enc') or 'text'
            repo_path = str(meta.get('repo') or ('files/' + rel + ('.b64' if enc == 'b64' else '')))
            raw = _fetch(repo_path, bases=bases, timeout=90.0, max_bytes=40 * 1024 * 1024)
            if enc == 'b64':
                raw = base64.b64decode(raw)
            if hashlib.sha256(raw).hexdigest() != want:
                raise RuntimeError('文件校验失败：%s' % rel)
            todo.append((rel, local, raw))
    except Exception as e:
        return {'ok': False, 'msg': '下载更新失败：%s（没有改动任何文件）' % str(e)[:140]}

    written = []
    for rel, local, data in todo:
        try:
            if os.path.isfile(local):
                bak = os.path.join(HERE, '_update_backup', rel.replace('/', os.sep))
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                shutil.copy2(local, bak)
            os.makedirs(os.path.dirname(local), exist_ok=True)
            tmp = local + '.updtmp'
            with open(tmp, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, local)
            written.append(rel)
        except Exception as e:
            return {'ok': False, 'msg': '写入失败（%s）：%s；已写入 %d 个文件，可再点一次更新重试'
                    % (rel, str(e)[:80], len(written)), 'partial': written}
    try:
        with io.open(os.path.join(HERE, 'VERSION'), 'w', encoding='utf-8') as f:
            f.write(latest + '\n')
    except Exception:
        pass
    # 只有改了「服务启动时载入内存的代码」才需要重启服务；只更新题库/标签/文档时
    # 直接重载页面即可（跟着 launch.py 的 CODE_FILES 走，否则 launch 不会判旧）。
    # 2026-12-27：data-only 更新如果回 restart=True，前端等 pid 变化会白等 25 秒。
    need_restart = any(('data/' + w) in written for w in RESTART_FILES)
    return {'ok': True, 'version': latest, 'current': cur, 'files': written,
            'count': len(written), 'restart': need_restart}


def restart(no_open=True):
    """拉起 data/launch.py：它会发现旧服务的代码戳过期，杀掉旧服务/worker 后重启。"""
    exe = sys.executable
    pw = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    if os.path.exists(pw):
        exe = pw
    args = [exe, os.path.join(HERE, 'launch.py')]
    if no_open:
        args.append('--no-open')
    flags = 0
    if os.name == 'nt':
        flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, cwd=ROOT, close_fds=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags)
    return True


def restart_later(delay=1.2):
    t = threading.Timer(delay, lambda: _try_restart())
    t.daemon = True
    t.start()


def _try_restart():
    try:
        restart()
    except Exception:
        pass
