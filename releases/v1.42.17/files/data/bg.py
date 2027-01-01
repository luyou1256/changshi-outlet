# -*- coding: utf-8 -*-
"""卡片背景：几套预设风格 + 上传的自定义背景图。

预设只用 CSS 渐变做，不带图片资源——一是不用管图片放哪，二是 1080×1920 的图
塞进 HTML 有几百 KB，纯渐变是零成本。自定义图走另一条路：裁成 1080×1920 后
以 base64 内联进 HTML，避免无头浏览器读 file:// 的坑。

自定义照片盖一层暗色遮罩（scrim），遮罩越重字越清楚、照片越淡。这个值不再让人手调，
上传时按图片亮度自动算：图越亮压得越狠，暗图几乎不压。
"""
import os
import io
import json
import base64
import hashlib

import themes

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, 'bg.json')
UPLOAD_DIR = os.path.join(HERE, 'bg')
W, H = 1080, 1920

# 预设 = themes.py 里的画面风格。这里只负责把清单和背景值转出去，
# 配色和装饰都在 themes 里改，别在这儿重复一份。
THUMB_DIR = os.path.join(HERE, 'previews', 'thumb')
DEFAULT = {'style': 'ink', 'file': '', 'scrim': 0.70}


def presets():
    out = []
    for k in themes.ORDER:
        th = themes.get(k)
        out.append({'id': k, 'name': th['name'], 'bg': th['bg'],
                    'thumb': '/theme-thumb/%s.jpg' % k,
                    'dy': th.get('dy', 'dark')})
    return out




def load():
    conf = dict(DEFAULT)
    if os.path.exists(CONF):
        try:
            conf.update(json.load(io.open(CONF, encoding='utf-8')))
        except Exception:
            pass
    # 老的 night/violet 这些名字已经不认了，统一退到墨黑
    if conf.get('style') not in themes.THEMES and conf.get('style') != 'custom':
        conf['style'] = 'ink'
    try:
        conf['scrim'] = min(0.92, max(0.35, float(conf.get('scrim', 0.70))))
    except Exception:
        conf['scrim'] = 0.70
    if conf.get('style') == 'custom' and not os.path.exists(path_of(conf.get('file'))):
        conf['style'] = 'ink'
    return conf


def save(conf):
    keep = {'style': conf.get('style') or 'ink',
            'file': conf.get('file') or '',
            'scrim': float(conf.get('scrim') or 0.70)}
    json.dump(keep, io.open(CONF, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return keep


def path_of(name):
    name = os.path.basename(name or '')
    return os.path.join(UPLOAD_DIR, name) if name else ''


def css(conf=None):
    """给 .q 用的 background 值。自定义图内联成 base64，截图时不依赖文件权限。"""
    conf = conf or load()
    if conf.get('style') == 'custom':
        p = path_of(conf.get('file'))
        if p and os.path.exists(p):
            raw = open(p, 'rb').read()
            b64 = base64.b64encode(raw).decode('ascii')
            a = conf.get('scrim', 0.70)
            return ("linear-gradient(rgba(8,10,13,%.2f), rgba(8,10,13,%.2f)), "
                    "url(data:image/jpeg;base64,%s) center/cover no-repeat, #0b0d10" % (a, a, b64))
    return themes.get(conf.get('style', 'ink'))['bg']


def crop_to_cover(data, out_path):
    """任意尺寸的图裁成 1080×1920（先等比放大到铺满，再居中裁掉多余）。

    手机拍的竖图、横图、超宽全景都走这一条；带透明通道的 PNG 先垫一层深色底，
    不然存成 JPEG 后透明处会变白，卡片上会出现一块亮斑。
    """
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im)
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA')
        canvas = Image.new('RGB', im.size, (18, 24, 29))
        canvas.paste(im, mask=im.split()[-1])
        im = canvas
    else:
        im = im.convert('RGB')
    im = ImageOps.fit(im, (W, H), method=Image.LANCZOS, centering=(0.5, 0.5))
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    im.save(out_path, 'JPEG', quality=88, optimize=True, progressive=True)
    # 平均亮度决定压多黑：亮图（雪景、白墙）要压到 0.9，暗图 0.45 就够
    g = im.convert('L')
    mean = sum(g.getdata()) / float(g.width * g.height)
    return out_path, mean


def save_upload(data, orig_name=''):
    """存一张背景图，文件名取内容哈希，重复上传不会堆垃圾。

    顺便按亮度定遮罩值返回给调用方——首页不再放那个三档下拉了，
    拍张白墙当背景还得自己猜该压几档，没道理。
    """
    name = 'bg-' + hashlib.md5(data).hexdigest()[:10] + '.jpg'
    out = path_of(name)
    _, mean = crop_to_cover(data, out)
    scrim = min(0.90, max(0.42, 0.34 + mean / 255.0 * 0.62))
    return {'name': name, 'scrim': round(scrim, 2)}


def listing():
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    files = []
    for f in sorted(os.listdir(UPLOAD_DIR)):
        if f.lower().endswith('.jpg'):
            p = path_of(f)
            files.append({'name': f, 'size': os.path.getsize(p),
                          'ts': int(os.path.getmtime(p))})
    files.sort(key=lambda x: -x['ts'])
    return files


if __name__ == '__main__':
    print(json.dumps(load(), ensure_ascii=False))
    print('风格', [p[0] for p in presets()])
    print('已上传', [f['name'] for f in listing()])
