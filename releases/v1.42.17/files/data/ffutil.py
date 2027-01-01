# -*- coding: utf-8 -*-
"""找 ffmpeg 的可执行文件。

为什么不直接用 imageio_ffmpeg.get_ffmpeg_exe()：它偶尔会抛
「No ffmpeg exe could be found」，而文件明明就在包里——
出片跑在常驻 worker（pythonw 起的进程）里时就是这样，
命令行走同一个函数却正常。这里改成自己按路径找，找到了直接用。
"""
import glob
import os
import sys


def find_ffmpeg():
    # 1. 环境变量（官方也认这个）
    env = os.environ.get('IMAGEIO_FFMPEG_EXE')
    if env and os.path.exists(env):
        return env

    # 2. 直接去 imageio_ffmpeg 的 binaries 目录里翻
    try:
        import imageio_ffmpeg
        d = os.path.join(os.path.dirname(imageio_ffmpeg.__file__), 'binaries')
        cands = sorted(glob.glob(os.path.join(d, 'ffmpeg*.exe')) +
                       glob.glob(os.path.join(d, 'ffmpeg*')))
        for c in cands:
            if os.path.isfile(c) and os.path.getsize(c) > 1 << 20:
                return c
    except Exception:
        pass

    # 3. 让 imageio 自己找一次（正常路径）
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass

    # 4. PATH
    for p in os.environ.get('PATH', '').split(os.pathsep):
        for name in ('ffmpeg.exe', 'ffmpeg'):
            f = os.path.join(p, name)
            if os.path.exists(f):
                return f
    return 'ffmpeg'


FFMPEG = find_ffmpeg()

if __name__ == '__main__':
    print(FFMPEG)
