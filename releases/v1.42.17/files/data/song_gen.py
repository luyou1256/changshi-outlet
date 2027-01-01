# -*- coding: utf-8 -*-
"""歌曲题库：从金曲名单里只取「传唱度够」的那批，再出题。

为什么要白名单：金曲名单是按「香港全年播放率」排的，1997 年之后大量是港澳本地红的
粤语歌，内地观众没听过——《无力挽回》《霸气情歌》这种，问答两端都尴尬。
所以这里是硬挑出来的、内地也有认知度的一批。

另外砍掉了「填词人是」这个题型：金曲页各届表格列顺序不统一，
实测把作曲者当成了填词人（《越难越爱》填词写成徐洛锵，实际是张美贤），整类不可靠。
"""
import io
import os
import re
import json
import random

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, 'song-bank.json')

# 内地听众有认知度的曲目（1983–2003 粤语黄金期 + 少量国语）
HOT = [
    '偏偏喜欢你', '世间始终你好', '你的眼神',
    'Monica', '似水流年', '爱在深秋', '酒矸倘卖无', '爱的根源',
    '爱情陷阱', '情已逝', '不羁的风', '顺流逆流',
    '当年情', '朋友', '月半弯', '几许风雨', '凝望',
    '大约在冬季', '祝福', '沉默是金', '傻女', '友谊之光',
    '千千阕歌', '千千阙歌', '真的爱你', '一生何求', '谁明浪子心',
    '夕阳之歌', '一生不变',
    '俾面派对', '夕阳醉了', '你知道我在等你吗', '特别的爱给特别的你', '相逢何必曾相识',
    '每天爱你多一些', '每天爱妳多一些', '一起走过的日子', '爱上一个不回家的人',
    '对不起我爱你', '对不起我爱妳', 'Amani',
    '潇洒走一回', '容易受伤的女人', '还是觉得你最好', '红茶馆',
    '海阔天空', '谢谢你的爱', '只想一生跟你走', '祇想一生跟你走', '执迷不悔', '独自去偷欢',
    '离开以后', '真永远', '浓情化不开',
    '情深说话未曾讲', '友情岁月', '妳的名字 我的姓氏', '你的名字我的姓氏',
    '中国人', '你快乐所以我快乐', '爱是永恒', '上海滩', '分分钟需要你', '小李飞刀', '印象',
    '情诫', '天下无双', '越吻越伤心',
    '左右手', '非走不可', '偿还',
    'K歌之王', '给自己的情书', '男人哭吧不是罪', '少女的祈祷',
    'Shall We Talk', '终身美丽', '玉蝴蝶', '痛爱',
    '遇见', '富士山下', '不能说的秘密', '说谎', '那些年',
]
HOT = set(HOT)

# 原唱与大众认知不一致的，一律不出「原唱」题
COVER_RISK = {
    '月亮代表我的心', '千千阕歌', '千千阙歌', '后来', '最初的梦想', '红日',
    '容易受伤的女人', '飘雪', '李香兰', '秋意浓', '一路上有你',
    '每天爱你多一些', '每天爱妳多一些', '每天爱你多一些', '遥远的她',
    '头发乱了', '对你爱不完', 'Monica', '不羁的风', '大约在冬季',
}

JUNK_PREFIX = re.compile(r'^(金奖|银奖|铜奖)[：:]\s*')

# opencc 的 t2s 不动这些异体字，但卡片上出现「妳」「祇」很别扭
FIX_CHAR = str.maketrans({'妳': '你', '祇': '只', '裏': '里', '著': '着'})

# 艺名随时间改过的，统一成大众认知的那个名字
ALIAS = {'王靖雯': '王菲', '陈慧娴': '陈慧娴'}


def norm(s):
    return s.translate(FIX_CHAR)


def load():
    d = json.load(io.open(BANK, encoding='utf-8'))
    out, seen = [], set()
    for x in d:
        name = norm(JUNK_PREFIX.sub('', x['song']).strip('《》 '))
        if name not in HOT:
            continue
        if name in seen:
            continue
        if len(x['singers']) != 1:
            continue
        singer = ALIAS.get(norm(x['singers'][0]), norm(x['singers'][0]))
        if not (1 < len(singer) <= 6):
            continue
        seen.add(name)
        out.append(dict(song=name, singer=singer, year=x['year'],
                        lyricist=(x.get('lyricist') or '').strip()))
    out.sort(key=lambda r: r['year'])
    return out


class Gen:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.items = load()
        self.singers = list(dict.fromkeys(x['singer'] for x in self.items))
        self.n = 0

    def _mk(self, stem, ans, distract, expl, diff=1):
        opts = list(distract) + [ans]
        self.rng.shuffle(opts)
        self.n += 1
        return dict(id='song-%04d' % self.n, t='opt', topic='音乐', stem=stem,
                    opts=opts, ans='ABCD'[opts.index(ans)], expl=expl, diff=diff)

    def _other_singers(self, x, k=3):
        """同年代优先：90 年代的题，干扰项给 90 年代的歌手，别拿 2020 年的来凑。"""
        near = [y['singer'] for y in self.items
                if abs(y['year'] - x['year']) <= 6 and y['singer'] != x['singer']]
        near = list(dict.fromkeys(near))
        if len(near) < k:
            near = [s for s in self.singers if s != x['singer']]
        return self.rng.sample(near, k)

    def original_singer(self, x):
        if x['song'] in COVER_RISK:
            return None
        stem = '歌曲《%s》的原唱是谁？' % x['song']
        return self._mk(stem, x['singer'], self._other_singers(x),
                        '《%s》由 %s 原唱，是十大中文金曲的获奖作品。'
                        % (x['song'], x['singer']))

    def which_year(self, x):
        if not (1983 <= x['year'] <= 2003):
            return None
        offs = [-4, -3, -2, -1, 1, 2, 3, 4]
        self.rng.shuffle(offs)
        ds = ['%d年' % (x['year'] + o) for o in offs[:3]]
        stem = '《%s》是哪一年度的十大中文金曲？' % x['song']
        return self._mk(stem, '%d年' % x['year'], ds,
                        '《%s》由 %s 演唱，入选 %d 年度十大中文金曲。'
                        % (x['song'], x['singer'], x['year']), diff=2)

    def singer_songs(self, singer):
        """「以下哪首是 X 的歌」——比问原唱更抗歧义，因为干扰项是别人的歌。"""
        mine = [x for x in self.items if x['singer'] == singer]
        if not mine:
            return None
        mine_x = self.rng.choice(mine)
        others = [x for x in self.items if x['singer'] != singer]
        if len(others) < 3:
            return None
        ds = [x['song'] for x in self.rng.sample(others, 3)]
        stem = '以下哪首歌是 %s 原唱的？' % singer
        return self._mk(stem, mine_x['song'], ds,
                        '《%s》是 %s 的代表作，曾入选十大中文金曲。' % (mine_x['song'], singer), diff=2)


def build(n=20, seed=0):
    g = Gen(seed)
    out = []
    pool = g.items[:]
    g.rng.shuffle(pool)
    i = 0
    # 不出「哪一年度」：1997 届是二十周年纪念奖，把 1978 年的《小李飞刀》也收了进来，
    # 按年份出题会变成错的
    kinds = ['singer', 'singer', 'songs']
    while len(out) < n and i < len(pool) * 3:
        x = pool[i % len(pool)]
        kind = kinds[len(out) % len(kinds)]
        r = None
        if kind == 'singer':
            r = g.original_singer(x)
        elif kind == 'year':
            r = g.which_year(x)
        elif kind == 'songs':
            r = g.singer_songs(x['singer'])
        if r:
            out.append(r)
        i += 1
    return out


if __name__ == '__main__':
    print('白名单命中 %d 首 / 名单 %d 条' % (len(load()), len(HOT)))
    items = build(18)
    for i, x in enumerate(items, 1):
        print('%2d. %s' % (i, x['stem']))
        print('    ' + '  '.join('%s.%s' % (k, v) for k, v in zip('ABCD', x['opts'])))
        print('    答案 %s ｜ %s' % (x['ans'], x['expl']))
    json.dump(items, io.open(os.path.join(HERE, 'song-sample.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
