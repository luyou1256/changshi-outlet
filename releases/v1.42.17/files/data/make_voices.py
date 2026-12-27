# -*- coding: utf-8 -*-
"""生成多音色对比音频：每个音色先报名，再念同一句题干。"""
import os, asyncio, subprocess

# 服务是 pythonw 起的，没有控制台；不给这个标志 ffmpeg 会各弹一个黑窗口
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
import edge_tts, imageio_ffmpeg

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'build')
os.makedirs(OUT, exist_ok=True)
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

VOICES = [
    ('晓晓', 'zh-CN-XiaoxiaoNeural'),
    ('晓伊', 'zh-CN-XiaoyiNeural'),
    ('晓北', 'zh-CN-liaoning-XiaobeiNeural'),
    ('晓妮', 'zh-CN-shaanxi-XiaoniNeural'),
    ('云扬', 'zh-CN-YunyangNeural'),
]
EXAMPLE = '驾驶机动车通过交叉路口要遵守交通信号。'


async def say(text, voice, path):
    if os.path.exists(path) and os.path.getsize(path) > 800:
        return
    await edge_tts.Communicate(text, voice, rate='+8%').save(path)


async def main():
    segs = []
    for i, (cn, v) in enumerate(VOICES, 1):
        p1 = os.path.join(OUT, f'vs{i}-name.mp3')
        p2 = os.path.join(OUT, f'vs{i}-text.mp3')
        await say(cn, v, p1)
        await say(EXAMPLE, v, p2)
        seg = os.path.join(OUT, f'voice-{i}-{cn}.mp3')
        subprocess.run([FFMPEG, '-y', '-hide_banner', '-loglevel', 'error',
                        '-i', p1, '-i', p2, '-filter_complex',
                        '[1:a]adelay=1100|1100[b];[0:a][b]amix=inputs=2:duration=longest:normalize=0,apad=whole_dur=8[a]',
                        '-map', '[a]', '-t', '7', '-c:a', 'libmp3lame', '-b:a', '128k', seg],
                       check=True, startupinfo=_hide())
        segs.append(seg)
        print('  ', i, cn, v)

    lst = os.path.join(OUT, 'voice-list.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        for s in segs:
            f.write("file '%s'\n" % s.replace('\\', '/'))
    final = os.path.join(OUT, 'voice-compare.mp3')
    subprocess.run([FFMPEG, '-y', '-hide_banner', '-loglevel', 'error',
                    '-f', 'concat', '-safe', '0', '-i', lst, '-c:a', 'libmp3lame', '-b:a', '128k', '-y', final], check=True, startupinfo=_hide())
    print('对比音频 ->', final, os.path.getsize(final), 'bytes')

asyncio.run(main())
