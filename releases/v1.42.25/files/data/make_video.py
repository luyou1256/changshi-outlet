# -*- coding: utf-8 -*-
"""一期完整流程：钩子 + 20 题 × (出题/揭晓)，配音与音效合成。"""
import os, json, asyncio, subprocess, re, io, hashlib, urllib.request
import edge_tts
import imageio_ffmpeg
import ai_client
import bg as bgconf
import themes
import settings
import opening

NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FRAMES = os.path.join(ROOT, 'frames')
OUTDIR = os.path.join(ROOT, 'build')
SFX = os.path.join(HERE, 'sfx')

from ffutil import find_ffmpeg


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

FFMPEG = find_ffmpeg()   # 见 ffutil.py：imageio 在 worker 里会找不到
VOICE = os.environ.get('VOICE', 'zh-CN-XiaoxiaoNeural')
RATE = os.environ.get('RATE', '+22%')
FPS = 60          # 卡片是静止的，60 帧只为让淡入淡出和滑动更顺
SFX_GAIN = 0.28      # 揭晓铃的增益：原始音效 RMS 比人声高 64%，乘 0.28 后约为 41%
# 倒计时单独一档，比揭晓铃再低 6.7 dB。按 RMS 算它本来就和人声持平，
# 可它是短促的「哒」，又落在停顿里，听感比配音响得多（用户反馈「太大声」）。
# 实测成片：倒计时 RMS -21 dB、人声 -21 dB，压到 0.13 后约 -28 dB，稳稳落在人声下面。
COUNTDOWN_GAIN = 0.13

# 开场念什么由 opening.py 决定（pipeline 会先把选中的那句写进环境变量）
# 2026-12-08 压节奏：原来 14.3 秒/题，一期 10 题 2 分 23 秒。
# 逐项收：倒计时 3.0→2.0（还够看一眼选项）、答案后停顿 0.5→0.2、
# 答与解析之间 0.32→0.2、两处前导留白各减 0.1。实测约 9 秒/题。
LEAD = 0.20
COUNTDOWN = 2.0
TAIL_ASK = 0.15
LEAD_TELL = 0.30
GAP = 0.20
TAIL_TELL = 0.20


def probe(path):
    p = subprocess.run([FFMPEG, '-i', path], capture_output=True, text=True,
                       encoding='utf-8', errors='ignore', startupinfo=_hide())
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)', p.stderr)
    if not m:
        # 把真实情况带出来：rc=5 表示 ffmpeg 起不来（进程被拦），
        # 和「文件真的读不出时长」是两回事，报错得能区分开。
        raise RuntimeError('读不出时长: %s | ffmpeg rc=%s | %s'
                           % (path, p.returncode, (p.stderr or '')[-160:]))
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def cache_file(text, prefix):
    """缓存名带上内容+音色+语速的哈希，换题换音色都不会误命中。"""
    key = hashlib.md5(('%s|%s|%s' % (text, VOICE, RATE)).encode('utf-8')).hexdigest()[:12]
    return os.path.join(OUTDIR, '%s-%s.mp3' % (prefix, key))


def clean_speech(t):
    """配音用文本：清掉会让 TTS 无谓停顿的空格。"""
    t = (t or '').replace('\u3000', ' ').replace('\xa0', ' ')
    t = re.sub(r'\s+(?=[，。、；：？！）】》」』])', '', t)
    t = re.sub(r'(?<=[（【《「『])\s+', '', t)
    t = re.sub(r'(?<=[\u4e00-\u9fa5])\s+(?=[\u4e00-\u9fa5])', '', t)
    return re.sub(r'\s{2,}', ' ', t).strip()


def tts_qwen(text, path, conf=None):
    """阿里百炼的语音合成。同步接口，吐一个音频 URL，再下回来。

    2026-11-29 加：edge-tts 的「播音腔」太重（14 个音色都是朗读腔），
    用户嫌 AI 味冲。百炼这边音色更拟人，还支持声音复刻。
    计费按输入字符数，一期 20 题约 1100 字，一毛钱出头。
    """
    # 必须接受调用方传进来的 conf：原来这里无参重读磁盘配置，
    # 把试听接口传的音色整个丢掉，于是选谁都返回存档里那个 Cherry。
    conf = dict(conf or ai_client.tts_conf())
    # 出片时服务端通过环境变量 VOICE 指定音色（首页/设置那个），优先用它。
    # 不这么兜的话，出片永远用磁盘里存档的音色，改了设置不生效。
    _ev = (os.environ.get('VOICE') or '').strip()
    if _ev and not _ev.startswith('zh-CN'):
        conf['voice'] = _ev
    key = conf['api_key']
    if not key:
        raise RuntimeError('配音模型没填 API Key（设置 → 配音模型）')
    base = conf['base_url'].rstrip('/')
    body = {'model': conf['model'],
            'input': {'text': text, 'voice': conf['voice'],
                      'language_type': 'Chinese'}}
    # 语速：RATE 是 edge 那种 '+22%' 写法，转成百炼的倍率
    try:
        pct = int((RATE or '+0%').replace('%', '').replace('+', ''))
        if pct:
            body['input']['speed'] = round(1 + pct / 100.0, 2)
    except Exception:
        pass
    # 注意路径：Qwen3-TTS 走 multimodal-generation（2026-11-29 实测），
    # 不是 CosyVoice 那个 /services/audio/tts/SpeechSynthesizer——
    # 后者在国内站会回 400 InvalidParameter「url error」。
    req = urllib.request.Request(
        base + '/services/aigc/multimodal-generation/generation',
        data=json.dumps(body).encode('utf-8'),
        headers={'Authorization': 'Bearer ' + key,
                 'Content-Type': 'application/json'},
        method='POST')
    j = json.loads(urllib.request.urlopen(req, timeout=90).read().decode('utf-8'))
    url = ((j.get('output') or {}).get('audio') or {}).get('url')
    if not url:
        raise RuntimeError('配音没返回音频：%s' % json.dumps(j, ensure_ascii=False)[:180])
    # 返回的下载地址是 http:// 的 OSS 链接。走 http 在沙箱/代理下会被拦 403，
    # 换成 https 就好——OSS 两种协议都支持，签名不看协议。
    if url.startswith('http://'):
        url = 'https://' + url[len('http://'):]
    data = urllib.request.urlopen(url, timeout=90).read()
    if len(data) < 800:
        raise RuntimeError('配音返回的音频太小（%d 字节）' % len(data))
    with open(path, 'wb') as f:
        f.write(data)


async def tts(text, path):
    text = clean_speech(text)
    if os.path.exists(path) and os.path.getsize(path) > 800:
        return
    engine = ai_client.tts_conf()['engine']
    # edge-tts 偶尔会抛 NoAudioReceived / ConnectionClosedBeforeAudio（1006，服务端偶发
    # 掐连接或限流，实测连续合成约 1/8 次撞上、单次还可能干等十几秒）。4 次短间隔重试
    # 在连续撞车时会一条台词卡死整片，改成 6 次、退避拉长（1.5/3/5/8/12/12 秒）。
    last = None
    waits = (1.5, 3.0, 5.0, 8.0, 12.0, 12.0)
    for i, wait in enumerate(waits):
        try:
            if engine == 'qwen':
                await asyncio.to_thread(tts_qwen, text, path)
            else:
                await edge_tts.Communicate(text, VOICE, rate=RATE).save(path)
            return
        except Exception as e:
            last = e
            if os.path.exists(path) and os.path.getsize(path) < 800:
                try:
                    os.remove(path)
                except OSError:
                    pass
            if i < len(waits) - 1:
                await asyncio.sleep(wait)
    raise last



def compress_expl(text, limit=34):
    """把官方解析压成一句完整的人话；宁可长一点，也不要留半句。"""
    t = re.sub(r'^[ABCD]项(正确|错误|说法正确|说法错误|中)[，、：:]?', '', text).strip()
    t = re.sub(r'^(本题|该题|此题)[^，。]*[，。]', '', t).strip()
    for sent in re.split(r'(?<=[。！？])', t):
        sent = sent.strip().strip('，、；')
        if len(sent) < 8:
            continue
        if any(k in sent[:6] for k in ('本题考查', '故本题', '因此选', '故答案')):
            continue
        if len(sent) <= limit:
            return sent if sent.endswith(('。', '！', '？')) else sent + '。'
        # 太长：在 limit 内最后一个逗号处断，留省略感
        head = sent[:limit]
        cut = max(head.rfind('，'), head.rfind('、'), head.rfind('；'))
        return (head[:cut] if cut > 10 else head) + '。'
    # 全是废话句时兜底：拿第一句，别让揭晓帧空着
    first = re.split(r'[。！？]', t)[0].strip()
    return (first + '。') if first else text[:30]


def answer_text(q):
    if q['t'] == 'judge':
        return '答案是：%s。' % ('正确' if q['ans'] == 'A' else '错误')
    return '答案是 %s。' % q['ans']


def bar_anim(start, dur, style, x=90, y=1510, w=750, h=6, steps=30):
    """倒计时进度条的动态滤镜。

    drawbox 的 w 写表达式只在初始化时算一次（实测三帧都是满格），所以拆成
    steps 段，每段固定宽度、用 enable 控制出现区间。30 段 = 每 0.1 秒跳 25px，
    60 帧下每段 6 帧，肉眼看是连续的。
    """
    color = '0x' + themes.get(style)['vars'].get('--motif', '#3ecf8e').lstrip('#').upper()
    out = []
    for i in range(steps):
        bw = int(w * (i + 1) / float(steps))
        a = start + dur * i / steps
        b = start + dur * (i + 1) / steps
        out.append("drawbox=x=%d:y=%d:w=%d:h=%d:color=%s@1:t=fill"
                   ":enable='between(t,%.3f,%.3f)'" % (x, y, bw, h, color, a, b))
    # 倒计时走完后到本段结束，保持满格
    out.append("drawbox=x=%d:y=%d:w=%d:h=%d:color=%s@1:t=fill:enable='gte(t,%.3f)'"
               % (x, y, w, h, color, start + dur))
    return ','.join(out)


def make_segment(img, tracks, dur, out, fade=True, extra_vf=''):
    """tracks: [(path, delay_ms, gain)]"""
    cmd = [FFMPEG, '-y', '-loop', '1', '-framerate', str(FPS), '-i', img]
    for t in tracks:
        cmd += ['-i', t[0]]
    parts, tags = [], []
    for i, t in enumerate(tracks, start=1):
        path, delay = t[0], t[1]
        gain = t[2] if len(t) > 2 else 1.0
        parts.append(f'[{i}:a]volume={gain},adelay={int(delay)}|{int(delay)}[a{i}]')
        tags.append(f'[a{i}]')
    parts.append('%samix=inputs=%d:duration=longest:normalize=0,'
                 'alimiter=limit=0.92,apad=whole_dur=120[a]' % (''.join(tags), len(tracks)))
    fo = max(0.0, dur - 0.18)
    # 开场那一帧不做淡入：这一帧就是封面，从黑场淡进来会让第 0 帧变成全黑，
    # 抽帧当封面时容易抽到黑屏
    fx = f'fade=t=in:st=0:d=0.18,fade=t=out:st={fo:.2f}:d=0.18,' if fade else ''
    _x = (extra_vf + ',') if extra_vf else ''
    # 输出尺寸跟着版式走。原来写死 1080:1920，横版的帧会被压回竖版。
    _lw, _lh = (1920, 1080) if (os.environ.get('ORIENT') or '').strip() == 'land' \
        else (1080, 1920)
    parts.insert(0, f'[0:v]scale={_lw}:{_lh},setsar=1,{fx}{_x}format=yuv420p[v]')
    cmd += ['-filter_complex', ';'.join(parts), '-map', '[v]', '-map', '[a]',
            '-t', f'{dur:.2f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17',
            '-x264-params', 'aq-mode=3',
            '-r', str(FPS), '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-ac', '2',
            '-movflags', '+faststart', out]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                       errors='ignore', startupinfo=_hide())
    if r.returncode != 0:
        raise RuntimeError('合成失败:\n' + r.stderr[-1400:])
    return out


async def main():
    # build/ 是配音缓存和分段输出目录。新机器部署时这个目录可能是空的或没建，
    # 这里兜底创建——2026-12-09 清理误删后就因为没这行出片挂第 4 步。
    os.makedirs(OUTDIR, exist_ok=True)
    quiz = json.load(io.open(os.path.join(HERE, 'episode.json'), encoding='utf-8'))
    segs = []
    t0 = 0.0

    # ---- 开场钩子（可跳过）----
    # 不做片头时：不念开场白、不挂封面帧，第 1 题直接从 0 秒开始，
    # 帧号也整体前移两位（q-1 就是第一题题干）。
    no_intro = os.environ.get('NO_INTRO', '1') == '1'
    # 横版 1920×1080：进度条坐标要跟着换（竖版那组 y=1510 在横版里在画面外）
    _land = (os.environ.get('ORIENT') or '').strip() == 'land'
    if not no_intro:
        hook_text = opening.speech()
        hook_mp3 = cache_file(hook_text, 'h')
        await tts(hook_text, hook_mp3)
        vh = probe(hook_mp3)
        dur = round(LEAD + vh + 0.6, 2)
        segs.append(make_segment(os.path.join(FRAMES, 'q-1.png'),
                                 [(hook_mp3, int(LEAD * 1000), 1.0)], dur,
                                 os.path.join(OUTDIR, 'seg-1.mp4'), fade=False))
        print(f'  钩子  配音{vh:4.1f}s 画面{dur:5.2f}s')
        t0 += dur

    for i, q in enumerate(quiz):
        a_idx, b_idx = ((2 * i + 1, 2 * i + 2) if no_intro
                        else (2 * i + 2, 2 * i + 3))
        stem_txt = re.sub(r'<[^>]+>', '', q['stem'])
        expl_txt = re.sub(r'<[^>]+>', '', q['expl'])

        f_ask = cache_file(stem_txt, 'q')
        f_ans = cache_file(answer_text(q), 'a')
        f_exp = cache_file(expl_txt, 'e')
        await tts(stem_txt, f_ask)
        await tts(answer_text(q), f_ans)
        await tts(expl_txt, f_exp)
        va, vb, vc = probe(f_ask), probe(f_ans), probe(f_exp)

        cd = LEAD + va
        d1 = round(cd + COUNTDOWN + TAIL_ASK, 2)
        # 出题帧右下角那条进度条，跟着倒计时音效一起走
        _bar = bar_anim(cd, COUNTDOWN, bgconf.load().get('style') or 'ink',
                        **({'x': 120, 'y': 1002, 'w': 790} if _land else {}))
        # 倒计时音效只有两声「嘟」（2026-12-08 裁的 countdown2.mp3）。
        # 原来那个是 3.02 秒三声嘟，倒计时只留 2 秒，第三声被切断后
        # 立刻接上揭晓的「叮」，用户听成「嘟嘟(半声)叮」。两声 + 叮才对。
        _cnt = os.path.join(SFX, 'countdown2.mp3')
        if not os.path.exists(_cnt):
            _cnt = os.path.join(SFX, 'countdown.mp3')
        segs.append(make_segment(os.path.join(FRAMES, f'q-{a_idx}.png'),
                                 [(f_ask, int(LEAD * 1000), 1.0),
                                  (_cnt, int(cd * 1000), COUNTDOWN_GAIN)],
                                 d1, os.path.join(OUTDIR, f'seg-{a_idx}.mp4'),
                                 extra_vf=_bar))

        ex = LEAD_TELL + vb + GAP
        d2 = round(ex + vc + TAIL_TELL, 2)
        segs.append(make_segment(os.path.join(FRAMES, f'q-{b_idx}.png'),
                                 [(os.path.join(SFX, 'ding.mp3'), 0, SFX_GAIN),
                                  (f_ans, int(LEAD_TELL * 1000), 1.0),
                                  (f_exp, int(ex * 1000), 1.0)],
                                 d2, os.path.join(OUTDIR, f'seg-{b_idx}.mp4')))
        print(f'  第{q["no"]}题 读{va:4.1f} 答{vb:3.1f} 解析{vc:4.1f}  '
              f'出题帧{d1:5.2f} 揭晓帧{d2:5.2f}  累计{t0 + d1 + d2:6.1f}s')
        t0 += d1 + d2

    lst = os.path.join(OUTDIR, 'list.txt')
    with io.open(lst, 'w', encoding='utf-8') as f:
        for s in segs:
            f.write("file '%s'\n" % s.replace('\\', '/'))
    final = settings.video_path(os.environ.get('VIDEO_NAME') or '',
                                 os.environ.get('EP_SUBDIR') or '')
    os.makedirs(os.path.dirname(final), exist_ok=True)
    r = subprocess.run([FFMPEG, '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                        '-c', 'copy', '-movflags', '+faststart', final],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='ignore', startupinfo=_hide())
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1200:])
    total = probe(final)
    print(f'\n音色 {VOICE}  语速 {RATE}')
    print(f'成品 {final}')
    print(f'总时长 {total:.1f}s ({int(total//60)}分{int(total%60)}秒)  '
          f'{os.path.getsize(final)/1048576:.1f}MB  {total/len(quiz):.1f}s/题')


if __name__ == '__main__':
    asyncio.run(main())
