# -*- coding: utf-8 -*-
"""把之前因为「答案有争议」剔掉的题救回来。

口径变了：争议本身能带讨论，只要答案站得住就能出。救法有三种，
按题的毛病挑一种：

1 题干少限定语 → 补上。比如「面积最大的省级行政区」含海域是海南、陆地是新疆，
  补成「陆地面积最大」就唯一了；想看讨论就另出一道「把管辖海域算进去…」。
2 答案写错了 → 改答案（彭城是徐州不是深圳、核试验之父是程开甲不是张蕴钰）。
3 干扰项里有另一个也说得通 → 换掉那一个。比如「七朝古都」安阳、开封都算，
  干扰项里就不能出现开封；「唐宋八大家不包括」杜甫白居易王维也都不属于，
  干扰项必须换成八大家里的人。

剩下真救不了的（段子、伪科学、要听出字形差别）还是不进。
每道题都带一个 avoid 清单：这些词绝对不能出现在干扰项里。
"""
import io
import os
import re
import sys
import difflib
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import ai_client
from ai_opts_huizong import valid, TOPICS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'rescue-unified.json')
CACHE = os.path.join(HERE, 'rescue-opts.json')
BATCH = 5

# stem / ans / topic / avoid / note
RESCUE = [
    # ── 家国批 ──
    dict(stem='嘉峪关是哪个朝代修建的长城关隘？', ans='明', topic='历史',
         note='嘉峪关是明长城西端起点，干扰项给别的朝代'),
    dict(stem='气温回升、降雨增多的节气是？', ans='雨水', topic='文化', avoid=['谷雨'],
         note='谷雨也降水多，不能当干扰项'),
    dict(stem='一年之中最冷的节气是？', ans='大寒', topic='文化', avoid=['小寒'],
         note='民间也有「小寒胜大寒」的说法，干扰项不要出现小寒'),
    dict(stem='彭城是哪座城市的古称？', ans='徐州', topic='历史', avoid=['深圳'],
         note='彭城是徐州的古称；深圳的别称是鹏城，别混'),
    dict(stem='鹏城是哪座城市的别称？', ans='深圳', topic='地理', avoid=['徐州'],
         note='深圳别称鹏城；徐州的古称是彭城，两题要分开'),
    dict(stem='广州被称为羊城，与哪个传说有关？', ans='五羊传说', topic='文化',
         note='五羊衔穗的传说'),
    dict(stem='下列哪一项不属于我国古代四大发明？', ans='瓷器', topic='历史',
         note='四大发明是造纸术、指南针、火药、印刷术，干扰项必须从这四个里选'),
    dict(stem='下面不属于中医类非物质文化遗产的是？', ans='青花瓷烧制技艺', topic='文化',
         note='干扰项要选中医类的，比如针灸、正骨、中药炮制'),
    dict(stem='我国第二大岛屿是？', ans='海南岛', topic='地理', avoid=['台湾岛'],
         note='第一是台湾岛，不能当干扰项'),
    dict(stem='四书当中不包含哪一本？', ans='春秋', topic='文化',
         note='四书是大学、中庸、论语、孟子；干扰项必须从这四本里选'),
    dict(stem='下列哪一项是公民的基本义务？', ans='依法服兵役', topic='国情',
         note='干扰项要用公民权利，比如选举权、言论自由、宗教信仰自由'),
    dict(stem='被称为“天府之国”的平原是？', ans='成都平原', topic='地理', avoid=['关中平原'],
         note='关中平原历史上也被这么叫，不能当干扰项'),
    dict(stem='剪纸属于我国哪一类非物质文化遗产？', ans='传统美术', topic='文化',
         note='官方名录里剪纸归传统美术'),
    dict(stem='我国民间公认的国花是？', ans='牡丹', topic='文化', avoid=['梅花'],
         note='国花没有正式确定，民间公认是牡丹'),

    # ── 汇总批 ──
    dict(stem='我国第一座完全自主设计建造的长江大桥是？', ans='南京长江大桥', topic='历史',
         avoid=['武汉长江大桥'], note='武汉长江大桥是苏联援建的'),
    dict(stem='“在家千日好”的下一句是？', ans='出门一时难', topic='文化', avoid=['出门事事难'],
         note='两个版本都有人用，选一时难，另一个不能当干扰项'),
    dict(stem='拾得他人遗失物拒不归还，可能构成什么罪？', ans='侵占罪', topic='法律',
         note='刑法第270条'),
    dict(stem='我国水能资源最丰富的河流是？', ans='长江', topic='地理'),
    dict(stem='被誉为“两弹元勋”的科学家是？', ans='邓稼先', topic='国情'),
    dict(stem='被誉为我国“核试验之父”的是？', ans='程开甲', topic='国情', avoid=['张蕴钰'],
         note='程开甲主持核试验技术，张蕴钰是核试验基地之父，两题分开出'),
    dict(stem='被誉为我国“核试验基地之父”的是？', ans='张蕴钰', topic='国情', avoid=['程开甲'],
         note='张蕴钰是我国核试验基地的首任司令员；程开甲是核试验之父'),
    dict(stem='被誉为我国“社会学之父”的是？', ans='费孝通', topic='国情', avoid=['吴文藻'],
         note='吴文藻也有人这么叫，不能当干扰项'),
    dict(stem='全日制学校除假期外，应当多久升挂一次国旗？', ans='每日', topic='国情', avoid=['每周'],
         note='国旗法第十二条：全日制学校除假期外每日升挂；每周一次说的是升旗仪式'),
    dict(stem='我国五大戏曲剧种不包括？', ans='昆曲', topic='文化',
         note='五大是京剧、越剧、黄梅戏、评剧、豫剧；干扰项必须从这五个里选'),
    dict(stem='灭火器使用的四字口诀是？', ans='提拔握压', topic='生活',
         note='干扰项要是同样四个字的动作词，但不能是对的'),
    dict(stem='记录南京大屠杀“百人斩”暴行的日本报纸是？', ans='《东京日日新闻》', topic='历史',
         avoid=['《每日新闻》'], note='每日新闻是它后来的名字，不能当干扰项'),
    dict(stem='731部队的正式名称是？', ans='关东军防疫给水部', topic='历史',
         avoid=['关东军第731部队'], note='731是通称，正式名是防疫给水部'),
    dict(stem='京剧脸谱中，包拯的黑脸代表什么性格？', ans='忠耿正直', topic='文化',
         note='黑脸也表勇猛，但这里限定包拯，答忠耿正直'),
    dict(stem='红军长征三大主力会师的地点是？', ans='会宁', topic='历史', avoid=['将台堡'],
         note='将台堡是红一方面军与红二方面军会师地，不能当干扰项'),
    dict(stem='我国刑法规定，已满多少周岁不满16周岁的人犯八类严重罪行应负刑事责任？',
         ans='14周岁', topic='国情', avoid=['12周岁'],
         note='12周岁只对特定情形负责，别混进干扰项'),
    dict(stem='诸葛亮出山辅佐刘备时大约多少岁？', ans='27岁', topic='历史', avoid=['26岁'],
         note='按虚岁算法是27岁'),
    dict(stem='“采菊东篱下”的下一句是？', ans='悠然见南山', topic='诗词', avoid=['悠然望南山'],
         note='教材统一用「见」，望是异文，不能当干扰项'),
    dict(stem='郑州大部分地区属于哪个流域？', ans='淮河流域', topic='地理', avoid=['黄河流域'],
         note='郑州辖区大部分属淮河流域'),
    dict(stem='下列不属于“唐宋八大家”的是？', ans='李白', topic='文化',
         avoid=['杜甫', '白居易', '王维'],
         note='扰项必须从八大家里选（韩愈、柳宗元、欧阳修、苏洵、苏轼、苏辙、王安石、曾巩）'),
    dict(stem='被称为“七朝古都”的城市是？', ans='开封', topic='历史', avoid=['安阳'],
         note='最普遍的说法是开封；安阳也自称七朝古都，所以安阳不能出现在干扰项里。'
              '干扰项用洛阳、南京、杭州这类真古都，但都不能是七朝古都；'
              '不要用三亚、拉萨这种不是古都的城市'),
    dict(stem='相传尧的两个女儿娥皇、女英投湘水后成为？', ans='湘夫人', topic='文化',
         note='干扰项用湘君、洛神、巫山神女、精卫这类神话人物，湘君是男性神灵，正好是错的'),

    # ── 用户提到的那个争议点，拆出来单出一道 ──
    dict(stem='有人说海南比新疆还大，这个说法成立的前提是？', ans='算上管辖海域', topic='地理',
         avoid=['算上陆地面积'],
         note='海南管辖海域约200万平方公里，大于新疆陆地面积166万；只说陆地就是新疆最大。'
              '干扰项给别的统计口径，但都不能成立'),
]

SYS = '''你是中文常识答题节目的命题编辑。给你一道题的题干和正确答案，配三个干扰项和一句解析。

最重要的一条：三个干扰项必须都是**明显错误**的，不能有任何一个是「也说得通」的答案。
这道题如果是那种观众会争论的题，更要保证干扰项一眼就不对——
宁可把干扰项取得远一点，也不要让观众有第二个答案可争。

其余要求：
1 与正确答案同一类别、同一颗粒度（问年代给年代，问人名给人名，问朝代给朝代）。
2 长度接近正确答案（相差不超过 2 字）。
3 三条互不重复，也不等于正确答案，不用「以上都对」「都不是」。
4 如果给了「必须避开」的答案，那些词一个都不能出现在干扰项里——它们其实也是对的。

解析 18-34 字，说清为什么是这个答案；有争议的地方用一句话点明口径，
比如「按陆地面积算」「按官方口径」「教材统一用这个版本」。

只输出 JSON 数组，一道题一个元素，i 照抄序号：
[{"i":1,"opts":["干扰1","干扰2","干扰3"],"expl":"解析"}]'''


def ask(batch, conf):
    lines = []
    for i, q in enumerate(batch, 1):
        s = '%d. %s\n   正确答案：%s' % (i, q['stem'], q['ans'])
        if q.get('avoid'):
            s += '\n   必须避开（这些也是对的，不能当干扰项）：' + '、'.join(q['avoid'])
        if q.get('note'):
            s += '\n   备注：' + q['note']
        lines.append(s)
    txt = ai_client.chat([{'role': 'system', 'content': SYS},
                          {'role': 'user', 'content': '\n'.join(lines)}],
                         conf=conf, temperature=0.4, max_tokens=1400, timeout=240)
    m = re.search(r'\[[\s\S]*\]', txt)
    if not m:
        raise ValueError('没返回 JSON：%s' % txt[:100])
    return json.loads(m.group(0))


def main(workers=4):
    conf = ai_client.load()
    done = {}
    if os.path.exists(CACHE):
        done = json.load(io.open(CACHE, encoding='utf-8'))
    todo = [q for q in RESCUE if q['stem'] not in done]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print('待生成 %d 道 / %d 批' % (len(todo), len(batches)), flush=True)
    lock = threading.Lock()

    def run(b):
        for attempt in range(3):
            try:
                rows = ask(b, conf)
                break
            except Exception as e:
                if attempt == 2:
                    with lock:
                        print('  批失败：%s' % str(e)[:80], flush=True)
                    return
                time.sleep(3 * (attempt + 1))
        got = {int(r.get('i', 0)): r for r in rows if isinstance(r, dict)}
        with lock:
            for i, q in enumerate(b, 1):
                r = got.get(i)
                if not r:
                    print('  缺：%s' % q['stem'][:20], flush=True)
                    continue
                opts = [str(x).strip() for x in (r.get('opts') or [])]
                expl = str(r.get('expl') or '').strip()
                bad = [o for o in opts if any(a in o or o in a for a in q.get('avoid', []))]
                if bad:
                    print('  撞争议项 %s → %s' % (q['stem'][:18], bad), flush=True)
                    continue
                if valid(q['ans'], opts, expl):
                    done[q['stem']] = {'opts': opts, 'expl': expl}
                else:
                    print('  校验不过 %s → %s | %s' % (q['stem'][:18], opts, expl[:20]), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, batches))
    json.dump(done, io.open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    out = []
    for i, q in enumerate(RESCUE, 1):
        c = done.get(q['stem'])
        if not c:
            continue
        allopts = [q['ans']] + c['opts']
        out.append(dict(id='rs-%03d' % i, src='补充', mod='争议补充', topic=q['topic'],
                        stem=q['stem'], opts=[{'k': 'ABCD'[j], 'v': v} for j, v in enumerate(allopts)],
                        ans='ABCD'[allopts.index(q['ans'])], expl=c['expl'],
                        neg=False, year='', region='', group=''))
    # 救回来的题没走过判重，得跟现有题库比一遍：
    # 题库里已经有「我国第二大的岛屿是？」这种，再来一道一模一样的没意义
    exist = []
    for f in ('huizong-unified.json', 'jiaguo-unified.json', 'k12-unified.json',
              'mh-unified.json', 'unified.json', 'facts-unified.json',
              'classics-unified.json', 'poem-unified.json', 'song-unified.json'):
        fp = os.path.join(HERE, f)
        if os.path.exists(fp):
            for y in json.load(io.open(fp, encoding='utf-8')):
                opts = [o['v'] for o in (y.get('opts') or [])]
                at = opts['ABCD'.index(y['ans'])] if len(opts) == 4 and y.get('ans') in 'ABCD' else ''
                exist.append((y['stem'], at))

    def norm(t):
        return re.sub(r'[^\u4e00-\u9fa5]', '', t or '')

    def dup(a, aa, b, ba):
        if norm(aa) != norm(ba) or not norm(aa):
            return False
        return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio() >= 0.72

    keep = []
    for x in out:
        at = x['opts']['ABCD'.index(x['ans'])]['v']
        if any(dup(x['stem'], at, s2, a2) for s2, a2 in exist):
            print('  已有同类题，跳过：%s' % x['stem'][:26])
            continue
        keep.append(x)
    out = keep

    json.dump(out, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n救回 %d / %d 道 → %s' % (len(out), len(RESCUE), os.path.basename(OUT)))
    for x in out:
        o = {y['k']: y['v'] for y in x['opts']}
        print('  [%s] %s' % (x['topic'], x['stem']))
        print('      ' + ' / '.join(o.values()) + '  ✔' + o[x['ans']])


if __name__ == '__main__':
    main()
