# -*- coding: utf-8 -*-
"""从用户提供的音效里切出倒计时与揭晓铃，对齐到整秒。"""
import os, subprocess

# 服务是 pythonw 起的，没有控制台；不给这个标志 ffmpeg 会各弹一个黑窗口
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
import imageio_ffmpeg

HERE = os.path.dirname(os.path.abspath(__file__))
SFX = os.path.join(HERE, 'sfx')
os.makedirs(SFX, exist_ok=True)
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

SRC = r'F:/WebDL/5c891c1fd951241878.mp3'
# 实测起音点：0.00 / 1.01 / 2.03 / 3.04（间隔 1.01 秒）
DING_AT = 3.04


def cut(src, start, dur, out, fade_out=0.0):
    af = f'atrim=start={start}:duration={dur},asetpts=N/SR/TB,volume=0.9'
    if fade_out > 0:
        af += f',afade=t=out:st={max(0, dur - fade_out)}:d={fade_out}'
    subprocess.run([FFMPEG, '-y', '-hide_banner', '-loglevel', 'error',
                    '-i', src, '-af', af, '-c:a', 'libmp3lame', '-b:a', '160k',
                    '-ar', '44100', '-ac', '2', out], check=True, startupinfo=_hide())
    print(out, os.path.getsize(out), 'bytes')


def main():
    # 前三声 = 三秒倒计时（0 / 1 / 2 秒各一下）
    cut(SRC, 0.0, 3.02, os.path.join(SFX, 'countdown.mp3'))
    # 第四声 = 揭晓铃
    cut(SRC, DING_AT, 1.35, os.path.join(SFX, 'ding.mp3'), fade_out=0.5)


if __name__ == '__main__':
    main()
