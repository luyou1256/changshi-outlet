# -*- coding: utf-8 -*-
"""在桌面建一个「双击即用」的快捷方式。

只跑一次即可。目标程序是当前解释器的无窗口兄弟 pythonw.exe（和 python.exe 同目录），
这样双击不会闪控制台。

2026-12-20 部署改造：原来依赖 pywin32（win32com），打包到别的电脑上没装这个包
就建不了快捷方式。改成调系统自带的 PowerShell（WScript.Shell COM），零额外依赖。
测试时可用环境变量 SHORTCUT_DIR 指定输出目录，避免覆盖真实桌面。
"""
import base64
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCH = os.path.join(HERE, 'launch.py')
ICON = os.path.join(HERE, 'icon.ico')
NAME = '常识补给站-出片台.lnk'


def gui_python():
    """python.exe → pythonw.exe（同目录），有就用它，没有就退回 python.exe。"""
    exe = sys.executable
    cand = os.path.join(os.path.dirname(exe), 'python' + 'w.exe')
    return cand if os.path.exists(cand) else exe


def desktop_dir():
    return (os.environ.get('SHORTCUT_DIR') or '').strip() or os.path.join(
        os.path.expanduser('~'), 'Desktop')


def make_lnk(desk, lnk):
    env = dict(os.environ,
               LNK_PATH=lnk,
               TARGET_PATH=gui_python(),
               ARGS='"%s"' % LAUNCH,
               WORK_DIR=HERE,
               ICON_PATH=ICON + ',0',
               DESC='Launch chupiantai')
    ps = (
        "$ErrorActionPreference = 'Stop'\n"
        "$ws = New-Object -ComObject WScript.Shell\n"
        "$sc = $ws.CreateShortcut($env:LNK_PATH)\n"
        "$sc.TargetPath = $env:TARGET_PATH\n"
        "$sc.Arguments = $env:ARGS\n"
        "$sc.WorkingDirectory = $env:WORK_DIR\n"
        "$sc.IconLocation = $env:ICON_PATH\n"
        "$sc.Description = $env:DESC\n"
        "$sc.WindowStyle = 7\n"
        "$sc.Save()\n"
        "$b = $ws.CreateShortcut($env:LNK_PATH)\n"
        "Write-Output ('TARGET=' + $b.TargetPath)\n"
        "Write-Output ('ARGS=' + $b.Arguments)\n"
        "Write-Output ('WORK=' + $b.WorkingDirectory)\n"
        "Write-Output ('ICON=' + $b.IconLocation)\n"
    )
    enc = base64.b64encode(ps.encode('utf-16-le')).decode('ascii')
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive',
                        '-EncodedCommand', enc],
                       capture_output=True, text=True, encoding='utf-8',
                       errors='ignore', env=env)
    if r.returncode != 0:
        raise RuntimeError('创建快捷方式失败：%s' % ((r.stderr or r.stdout or '')[:300]))
    return r.stdout.strip()


def main():
    desk = desktop_dir()
    if not os.path.isdir(desk):
        os.makedirs(desk, exist_ok=True)
    lnk = os.path.join(desk, NAME)
    assert os.path.exists(LAUNCH), LAUNCH
    out = make_lnk(desk, lnk)
    print('桌面目录:', desk)
    print('快捷方式:', lnk, os.path.getsize(lnk), 'B')
    for line in out.splitlines():
        print('  ', line)


if __name__ == '__main__':
    main()
