# -*- coding: utf-8 -*-
"""在服务进程内跑 pipeline 的某一步（按 STEP_ONLY 决定）。

为什么不用 worker：worker 里起过 Chrome 之后，它自己再起 ffmpeg 就一律
返回 rc=5（ACCESS_DENIED），配音合成必挂。服务进程起子进程是正常的，
所以把「要起 Chrome / ffmpeg 的那几步」挪到服务进程里做。

环境变量沿用 pipeline 那一套（STEP_ONLY、VOICE、TOPIC、OPENING…），
由 server 写进 os.environ 后调这个脚本。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pipeline

try:
    pipeline.main()
except SystemExit as e:
    raise
