# -*- coding: utf-8 -*-
"""从维基百科抓「十大中文金曲」历届得奖名单 → 歌名 / 原唱 / 年份 / 作词作曲。

两种页面格式都要处理：
- 现代届次是 wikitable：`|003||歌名||[[歌手]]||[[作词]]||...`
- 早期届次是列表：`* 《歌名》（主唱：[[歌手]] 作曲：... 填詞：...）`
- 另有「优秀国语歌曲奖」段落：`*歌名 - [[歌手]]`
"""
import io
import os
import re
import json
import time
import urllib.parse
import net
import opencc

_T2S = opencc.OpenCC('t2s')


def t2s(x):
    return _T2S.convert(x) if isinstance(x, str) else x

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'song-bank.json')

CN_DIGIT = '零一二三四五六七八九'


def int2cn(n):
    if n < 10:
        return CN_DIGIT[n]
    if n == 10:
        return '十'
    if n < 20:
        return '十' + CN_DIGIT[n % 10]
    tens, ones = divmod(n, 10)
    return CN_DIGIT[tens] + '十' + (CN_DIGIT[ones] if ones else '')


def split_links(s):
    """`[[A|B]]` → [B]，保留多个。"""
    out = []
    for m in re.finditer(r'\[\[([^\]|]+)(?:\|([^\]]+))?\]\]', s):
        name = (m.group(2) or m.group(1)).replace('　', '').strip()
        if name:
            out.append(name)
    return out


def plain(s):
    """去掉 wiki 标记，留下纯文字。"""
    s = re.sub(r'<ref[^>]*>[\s\S]*?</ref>', '', s)
    s = re.sub(r'<ref[^/>]*/>', '', s)
    s = re.sub(r'\{\{Link-yue\|([^|}]+)\|[^}]*\}\}', r'\1', s)
    s = re.sub(r'\{\{[^}]*\}\}', '', s)
    s = re.sub(r"'''|''", '', s)
    s = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'\2', s)
    s = re.sub(r'\[\[([^\]]+)\]\]', r'\1', s)
    return s.replace('　', '').strip()



HEAD = re.compile(r'^(={2,4})\s*(.+?)\s*\1\s*$')


def sections(wt, keys):
    """按 == 标题切段，只留标题里含 keys 的段落。其它表（歌手奖之类）不要。"""
    out, cur, keep = [], [], False
    for line in wt.split('\n'):
        m = HEAD.match(line.strip())
        if m:
            if keep:
                out.extend(cur)
            cur, keep = [], any(k in m.group(2) for k in keys)
            continue
        if keep:
            cur.append(line)
    if keep:
        out.extend(cur)
    return '\n'.join(out)


def fetch(n):
    title = '第%s屆十大中文金曲得獎名單' % int2cn(n)
    u = ('https://zh.wikipedia.org/w/api.php?action=parse&format=json&prop=wikitext'
         '&variant=zh-cn&page=' + urllib.parse.quote(title))
    d = json.loads(net.get(u, timeout=40, retries=2))
    if 'parse' not in d:
        raise RuntimeError('页面不存在')
    return d['parse']['wikitext']['*']


def parse(wt, year):
    wt = sections(wt, ('十大中文金曲', '國語歌曲', '国语歌曲')) or wt
    # 「十大中文金曲候選」表紧跟在得奖表后面，几十上百行，必须切掉
    cut = re.search(r'^.*(?:候選|候选).*$', wt, re.M)
    if cut:
        wt = wt[:cut.start()]
    songs = []

    # 表格行：|编号||歌名||主唱||作词||作曲……
    for line in wt.split('\n'):
        s = line.strip()
        if not s.startswith('|') or '||' not in s:
            continue
        cells = [c.lstrip('|').strip() for c in s.split('||')]
        if len(cells) < 3 or not cells[0].isdigit():
            continue
        name = plain(cells[1])
        singers = split_links(cells[2])
        if not name or not singers or len(name) > 20:
            continue
        songs.append(dict(song=name, singers=singers, year=year,
                          lyricist=plain(cells[3]) if len(cells) > 3 else '',
                          composer=plain(cells[4]) if len(cells) > 4 else ''))

    # 列表行：* 《歌名》（主唱：XXX 作曲：YYY）
    for line in wt.split('\n'):
        s = line.strip()
        if not s.startswith('*') or '《' not in s:
            continue
        m = re.match(r'\*+\s*《(.+?)》', s)
        if not m:
            continue
        name = plain(m.group(1)).strip()
        rest = s[m.end():]
        mm = re.search(r'(?:主唱|演唱)[：:]\s*(.+?)(?=作曲|填詞|填词|作詞|作词|編曲|编曲|$)', rest)
        if not mm:
            continue
        singers = split_links(mm.group(1)) or [plain(mm.group(1))]
        singers = [x for x in singers if x and len(x) <= 20]
        if not name or not singers:
            continue
        composer = ''
        mc = re.search(r'作曲[：:]\s*(.+?)(?=填詞|填词|作詞|作词|編曲|编曲|$)', rest)
        if mc:
            composer = plain(mc.group(1))
        songs.append(dict(song=name, singers=singers, year=year,
                          lyricist='', composer=composer))

    # 「歌名 - [[歌手]]」形式（多出现在国语歌曲奖段落）
    for line in wt.split('\n'):
        s = line.strip()
        if not s.startswith('*') or ' - ' not in s or '[[' not in s:
            continue
        m = re.match(r'\*+\s*(.+?)\s*-\s*(.+)$', s)
        if not m:
            continue
        name = plain(m.group(1)).strip('《》 ')
        singers = split_links(m.group(2))
        if not name or not singers or len(name) > 20:
            continue
        if any(x['song'] == name for x in songs):
            continue
        songs.append(dict(song=name, singers=singers, year=year,
                          lyricist='', composer=''))

    for x in songs:
        nm = t2s(x['song'])
        # 「富士山下 (陈奕迅歌曲)」这种消歧义后缀要去掉
        nm = re.sub(r'\s*[(（][^)）]*歌曲[^)）]*[)）]\s*$', '', nm)
        x['song'] = nm.strip('《》 ')
        x['singers'] = [t2s(v) for v in x['singers']]
        x['lyricist'] = t2s(x['lyricist'])
        x['composer'] = t2s(x['composer'])
    return songs


def main(start=1, end=45):
    rows, fails = [], []
    for n in range(start, end + 1):
        try:
            wt = fetch(n)
        except Exception:
            fails.append(n)
            print('  %2d 届 抓取失败' % n)
            continue
        got = parse(wt, 1977 + n)
        rows += got
        print('  %2d 届 %d 首' % (n, len(got)))
        time.sleep(0.9)

    seen, uniq = set(), []
    for r in rows:
        if r['song'] in seen:
            continue
        seen.add(r['song'])
        uniq.append(r)

    uniq.sort(key=lambda r: r['year'])
    json.dump(uniq, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n抓取 %d 届，失败 %d 届：%s' % (end - start + 1, len(fails), fails))
    print('合计 %d 首，去重后 %d 首 → %s' % (len(rows), len(uniq), OUT))
    for r in uniq[:12]:
        print('  %s 《%s》 %s' % (r['year'], r['song'], '/'.join(r['singers'])))


if __name__ == '__main__':
    main()
