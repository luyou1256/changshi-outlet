# -*- coding: utf-8 -*-
"""出片台的本机设置。目前只有一项：成品输出到哪个文件夹。

第一次选过就一直用那个文件夹；留空则输出到项目根目录（原来的行为）。
"""
import os
import io
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONF = os.path.join(HERE, 'settings.json')
NAME = 'episode-01.mp4'


def load():
    conf = {'out_dir': ''}
    if os.path.exists(CONF):
        try:
            conf.update(json.load(io.open(CONF, encoding='utf-8')))
        except Exception:
            pass
    d = (conf.get('out_dir') or '').strip().strip('"')
    # 目录被删了或者盘符不在了，就当没设，别让出片静默失败
    conf['out_dir'] = d if d and os.path.isdir(d) else ''
    return conf


def save(conf):
    keep = {'out_dir': (conf.get('out_dir') or '').strip()}
    json.dump(keep, io.open(CONF, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return keep


def video_path(name='', sub=''):
    """成品的完整路径。设了输出目录就用它，否则还是项目根目录。

    name 是「主题+编号.mp4」，也可以是「期目录/主题+编号.mp4」这种相对路径
    （2026-12-16 起每期一个文件夹）；sub 是期目录名，给了就拼在文件名前面。
    留空才沿用老的 episode-01.mp4。
    """
    d = load()['out_dir']
    base = d if d else ROOT
    fn = (name or '').strip()
    if fn:
        fn = fn.replace('\\', '/')
        # 只留相对路径里的普通段，盘符和 .. 一律剥掉（防止写到输出目录外面）
        parts = [p for p in fn.split('/') if p and p not in ('.', '..') and ':' not in p]
        fn = '/'.join(parts)
        if not fn.lower().endswith('.mp4'):
            fn += '.mp4'
    else:
        fn = NAME
    if sub:
        s = (sub or '').replace('\\', '/').strip('/')
        s = '/'.join(p for p in s.split('/') if p and p not in ('.', '..') and ':' not in p)
        if s:
            fn = s + '/' + os.path.basename(fn)
    return os.path.normpath(os.path.join(base, *fn.split('/')))


if __name__ == '__main__':
    print(json.dumps(load(), ensure_ascii=False))
    print(video_path())
