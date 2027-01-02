# -*- coding: utf-8 -*-
"""一次性导入：世界之最 冷门新题 30 道（2027-01-02，AI 生成+人工筛选核对），标签：世界之最。

筛选口径：避开题库已有考点（既有 106 道 + 从其它题池并进来的 231 道都查过）；只用公认、稳定、唯一答案的纪录；
剔除存疑/过时/有歧义题（如 青函隧道 vs 英法海底隧道、Pepper X 已超卡罗来纳死神、唐胡安池盐度争议等）。
来源标记：make_topic.save_to_bank('世界之最', ..., 'topic') → src='世界之最专题'，id 为 tp-0102xxxx-xx。
"""
from __future__ import annotations
import io, json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dedup, make_topic, pick, tag_bank

THEME = '世界之最'
TAGS_DEFAULT = {'世界之最': '地理'}
TAGS_TECH = {'世界之最': '科技'}
TECH_STEMS = {'世界上最贵的金属是哪一种？', '世界上最轻的金属是哪一种？',
              '世界上最长的铁路隧道是哪一条？', '世界上已知最深的洞穴是哪个？'}

# (题干, 正确答案, [干扰项x3], 解析, 难度)
RAW = [
    ('世界上最宽的海峡是哪个？', '德雷克海峡', ['白令海峡', '马六甲海峡', '莫桑比克海峡'],
     '德雷克海峡最宽约1120公里，是世界最宽海峡。', 'B'),
    ('世界上已知最深的洞穴是哪个？', '韦廖夫金洞', ['库鲁伯亚拉洞', '卢卡斯洞', '猛犸洞'],
     '韦廖夫金洞位于格鲁吉亚，深约2212米。', 'B'),
    ('世界上面积第二大的岛屿是哪个？', '新几内亚岛', ['加里曼丹岛', '马达加斯加岛', '苏门答腊岛'],
     '新几内亚岛面积约78.6万平方公里，仅次于格陵兰。', 'B'),
    ('俯冲速度最快的动物是哪种？', '游隼', ['金雕', '雨燕', '蜂鸟'],
     '游隼俯冲时速可超380公里，是最快的动物。', 'A'),
    ('闪电最频繁的湖泊是哪个？', '马拉开波湖', ['维多利亚湖', '贝加尔湖', '死海'],
     '委内瑞拉马拉开波湖一年闪电约120万次。', 'B'),
    ('世界上最毒的海蛇是哪一种？', '钩鼻海蛇', ['眼镜蛇', '竹叶青', '银环蛇'],
     '钩鼻海蛇毒液毒性极强，是最毒的海蛇。', 'B'),
    ('世界上最深的海底热泉位于哪里？', '开曼海沟', ['马里亚纳海沟', '大西洋中脊', '红海海沟'],
     '开曼海沟热泉深约4960米，是最深海底热泉。', 'B'),
    ('世界上最大的蘑菇是哪一种？', '蜜环菌', ['灵芝', '松茸', '冬虫夏草'],
     '美国俄勒冈州蜜环菌占地约9平方公里。', 'B'),
    ('潜水最深的哺乳动物是哪种？', '柯氏喙鲸', ['蓝鲸', '抹香鲸', '海豚'],
     '柯氏喙鲸可下潜近3000米，是最深潜哺乳动物。', 'B'),
    ('世界上最长的蛇是哪一种？', '网纹蟒', ['眼镜王蛇', '森蚺', '响尾蛇'],
     '网纹蟒最长记录约10米，是世界最长的蛇。', 'A'),
    ('世界上面积最大的沙岛是哪个？', '弗雷泽岛', ['长岛', '撒丁岛', '博拉岛'],
     '澳大利亚弗雷泽岛面积约1840平方公里。', 'B'),
    ('世界上最大的热泉群位于哪里？', '黄石国家公园', ['冰岛', '新西兰', '日本'],
     '美国黄石公园有约1万个热泉，规模最大。', 'A'),
    ('世界上最大的湖中岛是哪个？', '马尼图林岛', ['萨里岛', '巴芬岛', '维多利亚岛'],
     '加拿大马尼图林岛面积约2766平方公里。', 'B'),
    ('世界上体型最大的蛙是哪一种？', '非洲巨蛙', ['牛蛙', '箭毒蛙', '林蛙'],
     '非洲巨蛙体长可达32厘米，是最大的蛙。', 'A'),
    ('世界上最大的蜥蜴是哪一种？', '科莫多巨蜥', ['鬣蜥', '壁虎', '变色龙'],
     '印尼科莫多巨蜥体长可达3米，是最大蜥蜴。', 'A'),
    ('世界上最大的龟是哪一种？', '棱皮龟', ['象龟', '绿海龟', '玳瑁'],
     '棱皮龟体长可达2米，重约900公斤。', 'A'),
    ('世界上最大的水母是哪一种？', '狮鬃水母', ['海月水母', '箱水母', '僧帽水母'],
     '北极狮鬃水母触手可长37米，是最大水母。', 'B'),
    ('世界上最大的甲虫是哪一种？', '泰坦甲虫', ['独角仙', '锹甲', '金龟子'],
     '南美泰坦甲虫体长可达17厘米。', 'B'),
    ('世界上最大的蝴蝶是哪一种？', '亚历山大鸟翼蝶', ['凤蝶', '粉蝶', '蛱蝶'],
     '亚历山大鸟翼蝶翅展可达30厘米。', 'B'),
    ('世界上最大的蛾是哪一种？', '乌桕大蚕蛾', ['天蚕蛾', '蚕蛾', '夜蛾'],
     '乌桕大蚕蛾翅展可达30厘米，是最大蛾。', 'B'),
    ('世界上最大的啮齿动物是哪种？', '水豚', ['河狸', '松鼠', '老鼠'],
     '南美水豚体重可达65公斤，是最大啮齿动物。', 'A'),
    ('世界上最大的有袋类动物是？', '红袋鼠', ['树袋熊', '袋獾', '负鼠'],
     '澳洲红袋鼠体重可达90公斤。', 'A'),
    ('世界上最大的果实是哪一种？', '菠萝蜜', ['西瓜', '榴莲', '南瓜'],
     '菠萝蜜单果可重达50公斤，是最大果实。', 'A'),
    ('世界上生长最快的植物是哪一种？', '毛竹', ['桉树', '芭蕉', '向日葵'],
     '毛竹一天可长高约1米，是生长最快植物。', 'A'),
    ('世界上树干最粗的树是哪一种？', '百马树', ['银杏', '榕树', '北美红杉'],
     '墨西哥百马树树干直径约11.6米。', 'B'),
    ('世界上最贵的香料是哪一种？', '藏红花', ['胡椒', '肉桂', '丁香'],
     '藏红花按重量计是世界上最贵的香料。', 'B'),
    ('世界上最贵的金属是哪一种？', '锎', ['黄金', '铂金', '铑'],
     '锎每克约2700万美元，是最贵的金属。', 'B'),
    ('世界上最轻的金属是哪一种？', '锂', ['铝', '镁', '钛'],
     '锂密度约0.534克每立方厘米。', 'A'),
    ('世界上最高的雕像位于哪个国家？', '印度', ['中国', '日本', '巴西'],
     '印度团结雕像高182米，是世界最高雕像。', 'A'),
    ('世界上最长的铁路隧道是哪一条？', '圣哥达隧道', ['青函隧道', '英法海底隧道', '秦岭隧道'],
     '瑞士圣哥达隧道长约57公里，是世界最长。', 'A'),
]


def check_only():
    idx = dedup.build_index(dedup.load_bank())
    bad = 0
    for i, (stem, ans, wrong, expl, lv) in enumerate(RAW, 1):
        ok = (8 <= len(stem) <= pick.MAX_STEM and len(ans) <= pick.MAX_OPT
              and len(wrong) == 3 and len(set(wrong)) == 3 and ans not in wrong
              and all(len(o) <= pick.MAX_OPT for o in wrong) and 12 <= len(expl) <= 34)
        hit = dedup.find(idx, stem, limit=1)
        sc = hit[0][3] if hit else 0
        flag = '' if (ok and sc < 0.72) else '  <<<'
        if flag: bad += 1
        print('%2d %s stem=%d expl=%d sim=%.2f %s%s' % (
            i, 'OK' if ok else 'BAD', len(stem), len(expl), sc, (hit[0][1][:24] if hit else ''), flag))
    print('bad', bad, '| count', len(RAW))


def main():
    rng = random.Random(20270102)
    bank_file = os.path.join(HERE, 'topic-unified.json')
    before = len(json.load(io.open(bank_file, encoding='utf-8')))
    out = []
    for stem, ans, wrong, expl, lv in RAW:
        assert 8 <= len(stem) <= pick.MAX_STEM, (len(stem), stem)
        assert len(ans) <= pick.MAX_OPT, (len(ans), ans)
        assert len(wrong) == 3 and len(set(wrong)) == 3 and ans not in wrong, (stem, wrong)
        assert all(len(o) <= pick.MAX_OPT for o in wrong), (stem, wrong)
        assert 12 <= len(expl) <= 34, (len(expl), expl)
        four = list(wrong) + [ans]
        rng.shuffle(four)
        out.append({
            'stem': stem, 'opts': four, 'ans': 'ABCD'[four.index(ans)],
            'expl': expl, 'quote': expl, 'fact': expl,
            'level': lv, 'band': 'easy' if lv == 'A' else 'mid', 'slot': None,
            'type': '地理', 'point': stem,
        })
    n = make_topic.save_to_bank(THEME, out, 'topic')
    print('DONE 新增 %d 道（候选 %d）' % (n, len(out)))
    bank = json.load(io.open(bank_file, encoding='utf-8'))
    stems = {q[0] for q in RAW}
    tagged = 0
    for x in bank:
        if x.get('stem') in stems and (x.get('src') or '') == THEME + '专题':
            tag_bank.add_tags(x['id'], TAGS_TECH if x['stem'] in TECH_STEMS else TAGS_DEFAULT)
            tagged += 1
    print('新题打标签 %d 道' % tagged)
    print('库总数 %d -> %d' % (before, len(bank)))


if __name__ == '__main__':
    if '--check' in sys.argv: check_only()
    else: main()
