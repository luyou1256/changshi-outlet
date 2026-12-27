# -*- coding: utf-8 -*-
"""抖音快问快答抓题：下载 → 抽帧 → 定位答案帧 → 识别 → 判重 → AI审 → 入库。

思路：题目和选项都打在画面上，所以走读图，不走语音转写——语音识别会把
专名换成同音字（程开甲→程开家），而且拿不到选项。

用法：
    python grab.py https://v.douyin.com/xxx/ https://v.douyin.com/yyy/
    python grab.py --dry 链接    只出候选，不入库
    python grab.py --fps 2 链接  抽帧密度（默认 3 帧/秒）
"""

from __future__ import annotations

import argparse
import base64
import difflib
import json
import os
import random
import re
import shutil
import statistics
import subprocess

# 服务是 pythonw 起的，没有控制台；不给这个标志 ffmpeg 会各弹一个黑窗口
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import imageio_ffmpeg
from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ai_check
import ai_client
import ai_options
import dedup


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


FF = imageio_ffmpeg.get_ffmpeg_exe()
CACHE = os.path.join(HERE, '_dy_cache')
BANK_FILE = os.path.join(HERE, 'douyin-unified.json')
DROP_FILE = os.path.join(HERE, 'grab-dropped.json')
DISP_FILE = os.path.join(HERE, 'grab-disputed.json')

MOBILE_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
             'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 '
             'Mobile/15E148 Safari/604.1')
PC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')

VISION_MODEL = 'deepseek-chat'   # 不推理、能读图、最省
MIN_STEM, MAX_STEM = 5, 62
MAX_OPT_LEN = 12


# ---------------- 取流 ----------------

def resolve_short(url: str) -> str:
    """短链跟到底，取 aweme_id。"""
    m = re.search(r'/video/(\d{15,})', url or '')
    if m:
        return m.group(1)
    req = urllib.request.Request(url, headers={'User-Agent': MOBILE_UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        final = r.geturl()
    m = re.search(r'/video/(\d{15,})', final or '')
    if not m:
        raise RuntimeError('认不出视频 ID：%s' % final[:120])
    return m.group(1)


def fetch_stream(ctx, aid: str) -> dict:
    """开视频页并触发播放，截 MSE 拉出来的流地址。"""
    box = {'v': '', 'w': 0, 'h': 0, 'd': 0, 'desc': '', 'author': ''}

    def on_req(r):
        u = r.url
        if 'douyinvod' not in u:
            return
        if not box['v'] and 'media-video' in u:
            box['v'] = u

    def on_resp(r):
        if 'aweme/detail' not in r.url:
            return
        try:
            b = r.json()
        except Exception:
            return
        d = (b or {}).get('aweme_detail') if isinstance(b, dict) else None
        if isinstance(d, dict):
            box['desc'] = box['desc'] or (d.get('desc') or '')
            box['author'] = box['author'] or ((d.get('author') or {}).get('nickname') or '')

    pg = ctx.new_page()
    pg.on('request', on_req)
    pg.on('response', on_resp)
    try:
        pg.goto('https://www.douyin.com/', wait_until='domcontentloaded', timeout=45000)
        time.sleep(2.5)
        pg.goto('https://www.douyin.com/video/%s' % aid,
                wait_until='domcontentloaded', timeout=45000)
        time.sleep(3.5)
        try:
            pg.wait_for_selector('video', timeout=15000)
            m = pg.evaluate("""() => {
              const v = document.querySelector('video');
              v.muted = true; v.play().catch(e => 0);
              return {w:v.videoWidth, h:v.videoHeight, d:v.duration};
            }""")
            box.update(m)
        except Exception:
            pass
        t0 = time.time()
        while time.time() - t0 < 25 and not box['v']:
            time.sleep(0.4)
        if not box['desc']:
            try:
                box['desc'] = (pg.title() or '')[:80]
            except Exception:
                pass
    finally:
        pg.close()
    return box


def download(url: str, path: str) -> int:
    req = urllib.request.Request(url, headers={
        'User-Agent': PC_UA, 'Referer': 'https://www.douyin.com/',
        'Accept': '*/*', 'Accept-Encoding': 'identity'})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, 'wb') as f:
        shutil.copyfileobj(r, f)
    return os.path.getsize(path)


# ---------------- 抽帧与定位 ----------------

def extract(mp4: str, outdir: str, fps: float = 3.0):
    """抽帧。

    不删旧目录：一次删近千个文件会触发批量删除保护。改成按修改时间认本次
    生成的帧——旧帧如果是上次留下的、没被覆盖，mtime 是旧的，自然排除。
    """
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time() - 1
    subprocess.run([FF, '-y', '-loglevel', 'error', '-i', mp4,
                    '-vf', 'fps=%s' % fps, '-q:v', '2',
                    os.path.join(outdir, 'f_%05d.jpg')], check=True, startupinfo=_hide())
    files = []
    for f in sorted(os.listdir(outdir)):
        if not f.endswith('.jpg'):
            continue
        if os.path.getmtime(os.path.join(outdir, f)) >= t0:
            files.append(f)
    return files


def answer_score(path: str) -> float:
    """给一帧的「像不像答案页」打分。

    不用绝对黄量——背景本身是金色（宫殿、红墙金瓦那种）时会被淹没。
    改成 黄/(黄+白)：题面是白字，答案页有选项变金、白字变少，比值会跳。
    另外裁掉上下边缘，屋顶和地面的大片金色不参与计算。
    """
    im = Image.open(path).convert('HSV')
    w, hh = im.size
    im = im.crop((0, int(hh * 0.10), w, int(hh * 0.92))).resize((160, 90))
    h, s, v = im.split()
    ymask = ImageChops.multiply(ImageChops.multiply(
        h.point(lambda x: 255 if 26 <= x <= 52 else 0),
        s.point(lambda x: 255 if x >= 85 else 0)),
        v.point(lambda x: 255 if x >= 130 else 0))
    wmask = ImageChops.multiply(
        s.point(lambda x: 255 if x <= 45 else 0),
        v.point(lambda x: 255 if x >= 195 else 0))
    n = 160 * 90
    y = sum(ymask.histogram()[250:]) / n
    wht = sum(wmask.histogram()[250:]) / n
    return y / (y + wht + 0.01)


def locate_pairs(frame_dir: str, files, fps: float):
    """返回 [(题面帧路径, 答案帧路径, 答案时刻)]。

    不用固定的黄占比阈值——背景本身偏金的时候（比如故宫那期）会全线误判。
    改成看每帧相对「前 1.5 秒」的提升倍数，这样跟背景无关。
    """
    ratios = [answer_score(os.path.join(frame_dir, f)) for f in files]
    n = len(ratios)
    # 参考值取「前 3 秒的 25 分位」而不是中位数：答案帧本身会占窗口的一部分，
    # 用中位数会被自己抬高，用低分位才稳。
    win = max(6, int(fps * 3))
    lifts = []
    for i in range(n):
        lo = max(0, i - win)
        seg = sorted(ratios[lo:i + 1])
        ref = seg[max(0, int(len(seg) * 0.25))] if seg else ratios[i]
        lifts.append(ratios[i] / max(ref, 0.02))

    spans, cur = [], None
    for i, lf in enumerate(lifts):
        if lf >= 1.18:
            cur = [i, i] if cur is None else [cur[0], i]
        elif cur:
            spans.append(cur)
            cur = None
    if cur:
        spans.append(cur)

    cand = [(max(range(a, b + 1), key=lambda k: lifts[k]), a, b) for a, b in spans]

    # 间隔不到 1.8 秒的当成同一题的两次抖动，留 lift 更大的那个
    min_gap = int(fps * 1.8)
    merged = []
    for bi, a, b in cand:
        if merged and bi - merged[-1][0] < min_gap:
            if lifts[bi] > lifts[merged[-1][0]]:
                merged[-1] = (bi, a, b)
            continue
        merged.append((bi, a, b))

    out = []
    for k, (ai, a, b) in enumerate(merged):
        prev_end = merged[k - 1][2] if k else -1     # 别取到上一题的答案帧
        # 题面帧取答案窗口前 1-2 帧：那时正确项还没变金，题干和四个选项都完整
        si = max(prev_end + 1, a - 2, 0)
        if si >= ai:
            si = max(prev_end + 1, ai - 1, 0)
        # 答案帧往往只有一两帧宽，末尾还跟着淡出过渡。这里按优先级给几个
        # 候选帧，由调用方逐个试，读到答案文字的那个才算数。
        cands = [j for j in (a, a + 1, b, b - 1, a + 2) if a <= j <= b and j > si]
        out.append((si, list(dict.fromkeys(cands))[:4], round(ai / fps, 1)))
    return out, statistics.median(ratios) if ratios else 0.0


# ---------------- 读图 ----------------

Q_PROMPT = '''这是"知识快问快答"短视频的一帧截图。读出画面上的题目和四个选项。

只输出 JSON，不要任何解释：
{"stem":"题干原文，去掉题号","opts":["A选项","B选项","C选项","D选项"]}

要求：逐字照抄，不要改写、不要补字、不要纠错。选项不要带 "A:" 之类的字母前缀。'''

A_PROMPT = '''这是"知识快问快答"短视频的答案揭晓帧。正确选项会被高亮成金色，
并且画面底部通常单独打出答案文字。

只输出 JSON，不要任何解释：
{"stem":"题干原文","opts":["A选项","B选项","C选项","D选项"],
 "answer_key":"A或B或C或D","answer_text":"画面底部单独显示的答案文字，没有就填空"}

answer_key 必须依据高亮颜色判断，不要凭你对知识的了解去猜。'''


def parse_json(s: str) -> dict:
    s = (s or '').strip()
    s = re.sub(r'^```(?:json)?|```$', '', s, flags=re.M).strip()
    m = re.search(r'\{[\s\S]*\}', s)
    if not m:
        raise ValueError('没有 JSON')
    return json.loads(m.group(0))


def ask_vision(path: str, prompt: str, retries: int = 2) -> dict:
    b64 = base64.b64encode(open(path, 'rb').read()).decode()
    cfg = json.load(open(os.path.join(HERE, 'ai-config.json'), encoding='utf-8'))
    base = (cfg.get('base_url') or 'https://api.deepseek.com/v1').rstrip('/')
    key = cfg.get('api_key') or ''
    if not key:
        raise RuntimeError('没配 DeepSeek API Key')
    payload = {
        'model': VISION_MODEL,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': prompt},
            {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}},
        ]}],
        'max_tokens': 500, 'temperature': 0,
    }
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(
                base + '/chat/completions',
                data=json.dumps(payload).encode(),
                headers={'Content-Type': 'application/json',
                         'Authorization': 'Bearer ' + key})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode())
            return parse_json(d['choices'][0]['message']['content'])
        except Exception as e:
            last = e
            time.sleep(1.5)
    raise RuntimeError('读帧失败：%s' % str(last)[:120])


def clean_stem(s: str) -> str:
    s = (s or '').strip()
    s = re.sub(r'^\s*\d+\s*[.、．)）]\s*', '', s)      # 去掉题号
    s = re.sub(r'\s+', ' ', s)
    return s.strip()


def clean_opt(s: str) -> str:
    s = (s or '').strip()
    s = re.sub(r'^[A-Da-d]\s*[:：.、]\s*', '', s)
    return s.strip()


def fill_options(stem: str, ans_text: str):
    """选项不全时，用正确答案现造三个同类干扰项。

    这是项目里早就有的能力（ai_options.ask，题库补选项一直在用它），
    抓取链路直接复用同一套，不要另起炉灶。
    """
    opts3, _expl = ai_options.ask({'stem': stem, 'ans': ans_text}, None)
    opts = [ans_text] + [o for o in opts3 if o and o != ans_text]
    if len(opts) != 4 or len(set(opts)) != 4:
        return None
    if any(len(o) > MAX_OPT_LEN for o in opts):
        return None
    return opts


def _shuffle(opts, ans_text):
    """选项顺序打散，答案字母跟着变，别让补出来的题全是 A。"""
    order = list(range(4))
    random.shuffle(order)
    new = [opts[i] for i in order]
    return new, 'ABCD'[new.index(ans_text)]


def normalize_item(q: dict, a: dict | None):
    """把两帧的结果合成一道题。合成不了返回 None。"""
    stem = clean_stem(q.get('stem') or (a or {}).get('stem') or '')
    if not stem or len(stem) < MIN_STEM or len(stem) > MAX_STEM:
        return None

    # 题面帧和答案帧必须是同一道题。配对错位时答案会被安到别的题头上，
    # 这种错最隐蔽——数字看着都对，就是张冠李戴。
    a_stem = clean_stem((a or {}).get('stem') or '')
    if a_stem and difflib.SequenceMatcher(
            None, dedup.norm(stem), dedup.norm(a_stem)).ratio() < 0.60:
        return None

    text = ((a or {}).get('answer_text') or '').strip()
    if not text:
        # 答案页底部一定有一行答案文字。读不到就说明这帧多半不是答案页，
        # 光靠颜色猜出来的字母不可信——实测会把「红孩儿」读成「黑熊精」。
        return None

    opts = [clean_opt(x) for x in (q.get('opts') or (a or {}).get('opts') or [])]
    complete = (len(opts) == 4 and all(opts)
                and len(set(opts)) == 4
                and max(len(o) for o in opts) <= MAX_OPT_LEN)

    if not complete:
        # 视频只给了题干没给选项：把底部那行答案当正确项，现造干扰项补全
        if not (2 <= len(text) <= MAX_OPT_LEN):
            return None
        try:
            filled = fill_options(stem, text)
        except Exception:
            return None
        if not filled:
            return None
        opts, key = _shuffle(filled, text)
        return {'stem': stem, 'opts': opts, 'ans': key, '_ans_source': 'ai_fill'}

    key = ((a or {}).get('answer_key') or '').strip().upper()[:1]
    best, score = '', 0.0
    for i, o in enumerate(opts):
        s = difflib.SequenceMatcher(None, dedup.norm(o), dedup.norm(text)).ratio()
        if dedup.norm(o) and dedup.norm(o) == dedup.norm(text):
            s = 1.0
        if s > score:
            best, score = 'ABCD'[i], s
    if score >= 0.85:
        key = best
    if key not in ('A', 'B', 'C', 'D'):
        return None
    return {'stem': stem, 'opts': opts, 'ans': key,
            '_ans_source': 'text' if score >= 0.85 else 'color'}


# ---------------- 主流程 ----------------

def collect(urls, fps, headless=True):
    """下载 + 抽帧 + 配对 + 读图，返回候选列表。"""
    from playwright.sync_api import sync_playwright

    cands, metas = [], []
    os.makedirs(CACHE, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=headless,
                                    args=['--disable-blink-features=AutomationControlled',
                                          '--autoplay-policy=no-user-gesture-required',
                                          '--mute-audio'])
        ctx = browser.new_context(user_agent=PC_UA,
                                  viewport={'width': 1280, 'height': 800},
                                  locale='zh-CN')
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")

        for url in urls:
            t0 = time.time()
            try:
                aid = resolve_short(url)
            except Exception as e:
                print('  [跳过] 解析链接失败：%s' % str(e)[:90])
                continue
            d = os.path.join(CACHE, aid)
            os.makedirs(d, exist_ok=True)
            mp4 = os.path.join(d, 'video.mp4')

            meta = {'url': url, 'aweme_id': aid}
            meta_path = os.path.join(d, 'meta.json')
            if os.path.exists(mp4) and os.path.getsize(mp4) > 100000:
                # 缓存视频不再开浏览器，作者和标题从旁边存的 meta.json 取
                if os.path.exists(meta_path):
                    try:
                        meta.update(json.load(open(meta_path, encoding='utf-8')))
                    except Exception:
                        pass
                print('  [%s] 用缓存视频 %.1fMB' % (aid, os.path.getsize(mp4) / 1048576))
            else:
                st = fetch_stream(ctx, aid)
                if not st['v']:
                    print('  [%s] 没拿到流地址，跳过' % aid)
                    continue
                try:
                    size = download(st['v'], mp4)
                except Exception as e:
                    print('  [%s] 下载失败：%s' % (aid, str(e)[:100]))
                    continue
                meta.update({'w': st['w'], 'h': st['h'], 'duration': st['d'],
                             'desc': st['desc'], 'author': st['author']})
                json.dump({k: meta.get(k) for k in
                           ('aweme_id', 'w', 'h', 'duration', 'desc', 'author')},
                          open(meta_path, 'w', encoding='utf-8'), ensure_ascii=False)
                print('  [%s] %s | %s | %dx%d %.0fs | %.1fMB'
                      % (aid, st['author'] or '?', (st['desc'] or '')[:26],
                         st['w'], st['h'], st['d'], size / 1048576))

            # 抽帧 + 定位
            fdir = os.path.join(d, 'frames')
            files = extract(mp4, fdir, fps)
            prs, base = locate_pairs(fdir, files, fps)
            print('  抽帧 %d 张，定位到 %d 个答案帧（背景黄占比 %.4f）'
                  % (len(files), len(prs), base))
            if not prs:
                print('  没找到答案帧，可能这个号不给答案，跳过')
                continue

            # 识别：题面帧和答案帧各问一次
            def one(pair):
                si, ans_idx, t = pair
                sj = os.path.join(fdir, files[si])
                try:
                    q = ask_vision(sj, Q_PROMPT)
                except Exception:
                    return None, ''
                # 窗口内的候选帧挨个试，第一个能读出答案文字并配上的就用
                for ci in ans_idx:
                    aj = os.path.join(fdir, files[ci])
                    try:
                        aa = ask_vision(aj, A_PROMPT)
                    except Exception:
                        continue
                    it = normalize_item(q, aa)
                    if not it:
                        continue
                    it['_t'] = t
                    it['_aweme'] = aid
                    it['_author'] = meta.get('author', '')
                    it['_desc'] = meta.get('desc', '')
                    it['_stem_frame'] = sj
                    it['_ans_frame'] = aj
                    return it, ''
                return None, ''

            with ThreadPoolExecutor(max_workers=4) as ex:
                for it, err in ex.map(one, prs):
                    if it:
                        cands.append(it)
            meta.update({'found': len(prs),
                         'kept': len([c for c in cands if c.get('_aweme') == aid])})
            metas.append(meta)
            print('  [%s] 读到 %d 道（用时 %.0fs）' % (aid, len(cands), time.time() - t0))
        browser.close()

    return cands, metas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('urls', nargs='+')
    ap.add_argument('--dry', action='store_true', help='只出候选，不入库')
    ap.add_argument('--fps', type=float, default=3.0)
    ap.add_argument('--show', action='store_true', help='打开浏览器窗口')
    args = ap.parse_args()

    print('抓取 %d 个链接' % len(args.urls))
    cands, metas = collect(args.urls, args.fps, headless=not args.show)
    # 同一道题可能因为答案帧抖动被抓两次，按题干收一次
    seen, uniq = set(), []
    for c in cands:
        k = dedup.norm(c['stem'])
        if k and k not in seen:
            seen.add(k)
            uniq.append(c)
    if len(uniq) != len(cands):
        print('同题去重：%d → %d' % (len(cands), len(uniq)))
    cands = uniq
    print('\n合计读到 %d 道' % len(cands))
    filled = [c for c in cands if c.get('_ans_source') == 'ai_fill']
    if filled:
        print('其中 %d 道视频没给选项，干扰项是现造的：' % len(filled))
        for c in filled:
            print('   %s  %s' % (c['ans'], c['stem']))
    if not cands:
        return

    # 判重（对现有题库）
    index = dedup.build_index(dedup.load_bank())
    print('题库 %d 道参与判重' % len(index))
    keep, dups = [], []
    for it in cands:
        hit = dedup.find(index, it['stem'])
        if hit and hit[0][3] >= 0.85:
            it['_dup'] = {'id': hit[0][0], 'stem': hit[0][1], 'ans': hit[0][2],
                          'score': round(hit[0][3], 3)}
            dups.append(it)
        else:
            keep.append(it)
    print('判重：重复 %d，新题 %d' % (len(dups), len(keep)))

    # AI 审
    print('AI 审题中…')
    for c in keep:
        c['_id'] = 'dy-%s-%d' % (c.get('_aweme', 'x'), int(round(c.get('_t', 0) * 10)))
    items = [{'id': c['_id'], 'stem': c['stem'], 'opts': c['opts'],
              'ans': c['ans'], 'expl': ''} for c in keep]
    checked = ai_check.check_items(items, workers=4) if items else []

    ok, fixed, disputed, dropped = [], [], [], []
    for c, ck in zip(keep, checked):
        ai = ck.get('ai') or {}
        c['_ai'] = ai
        if ai.get('error'):
            disputed.append(c)
            continue
        if not ai.get('stem_ok', True) or ai.get('verdict') == 'drop':
            dropped.append(c)
            continue
        if not ai.get('answer_ok', True):
            disputed.append(c)
            continue
        c['expl'] = ai.get('expl_new') or ''
        (fixed if ai.get('verdict') == 'fix' else ok).append(c)

    print('AI 审：可用 %d（含改解析 %d），存疑 %d，剔除 %d'
          % (len(ok) + len(fixed), len(fixed), len(disputed), len(dropped)))

    # 打标签，给 pick.py 分池用
    try:
        import tag_bank
        for c in ok + fixed:
            tags = tag_bank.rule_tag(c['stem'])
            c['topic'] = next(iter(tags), '') or '常识'
    except Exception as e:
        print('打标签失败（不影响入库）：', str(e)[:60])

    def rec(c):
        return {'stem': c['stem'], 'opts': c['opts'], 'ans': c['ans'],
                'aweme_id': c.get('_aweme'), 'author': c.get('_author', ''),
                'desc': c.get('_desc', ''), 't': c.get('_t'),
                'ai': c.get('_ai'), 'dup': c.get('_dup')}

    # 落盘
    if not args.dry:
        bank = []
        if os.path.exists(BANK_FILE):
            bank = json.load(open(BANK_FILE, encoding='utf-8'))
        have = {x.get('id') for x in bank}
        add = []
        for c in ok + fixed:
            if c['_id'] in have:
                continue
            add.append({
                'id': c['_id'], 'src': '抖音', 'mod': '快问快答',
                'topic': c.get('topic') or '常识',
                'stem': c['stem'],
                'opts': [{'k': 'ABCD'[i], 'v': v} for i, v in enumerate(c['opts'])],
                'ans': c['ans'], 'expl': c.get('expl') or '', 'neg': False,
                'grab': {'aweme_id': c.get('_aweme'), 'author': c.get('_author', ''),
                         't': c.get('_t'), 'ans_by': c.get('_ans_source')},
            })
        bank.extend(add)
        json.dump(bank, open(BANK_FILE, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print('已写入 %s，新增 %d 道（库内共 %d 道）'
              % (os.path.basename(BANK_FILE), len(add), len(bank)))

        for path, rows in ((DROP_FILE, dropped), (DISP_FILE, disputed)):
            old = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else []
            old.extend([rec(r) for r in rows])
            json.dump(old, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('存疑/剔除已记入 %s、%s'
              % (os.path.basename(DISP_FILE), os.path.basename(DROP_FILE)))

    report = {'metas': metas, 'ok': len(ok) + len(fixed), 'dup': len(dups),
              'disputed': len(disputed), 'dropped': len(dropped)}
    # 控制台报告
    print('\n' + '=' * 60)
    for c in ok + fixed:
        print('[入库] %s  %s' % (c['ans'], c['stem']))
        print('       %s' % ' / '.join(c['opts']))
        if c.get('expl'):
            print('       解析：%s' % c['expl'])
    for c in dups:
        print('[重复] %s  (库内 %s, 相似 %.2f, 库答案 %s)'
              % (c['stem'][:34], c['_dup']['id'], c['_dup']['score'], c['_dup']['ans']))
    for c in disputed:
        print('[存疑] %s  %s' % (c['stem'][:36], (c.get('_ai') or {}).get('reason', '')[:40]))
    for c in dropped:
        ai = c.get('_ai') or {}
        print('[剔除] %s  %s' % (c['stem'][:36], (ai.get('reason') or ai.get('stem_issue') or '')[:44]))
    print('=' * 60)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
