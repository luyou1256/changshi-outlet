# -*- coding: utf-8 -*-
"""古文/名篇：不考内容，只考「谁写的」「哪个朝代」。

为什么要单独一张表：诗词库那 56 首是「有句子可背」的，但《出师表》《岳阳楼记》
这类散文名篇，观众背不出句子，却都知道是谁写的——这类题不该因为「没有可接的下一句」
就被排除在外。

朝代口径上做了取舍：只用 先秦/汉/唐/宋/元/明/清 出朝代题。
三国、魏晋的作品（《出师表》《兰亭集序》《桃花源记》）归属有争议，
只出「作者是谁」，不问朝代。
"""
import io
import os
import random
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'classics-unified.json')

# (篇名, 作者, 朝代, 一句话说明)
WORKS = [
    # 先秦
    ('论语', '孔子及其弟子', '先秦', '记录孔子及其弟子言行的语录体著作，儒家经典之首。'),
    ('道德经', '老子', '先秦', '又称《老子》，五千言，道家学派的开山之作。'),
    ('庄子', '庄周', '先秦', '又称《南华经》，以寓言说理，「逍遥游」「齐物论」出自其中。'),
    ('孟子', '孟子及其弟子', '先秦', '主张性善论与仁政，「得道多助，失道寡助」出自其中。'),
    ('诗经', '佚名', '先秦', '我国最早的诗歌总集，收西周至春秋诗歌三百余篇。'),
    ('离骚', '屈原', '先秦', '楚辞代表作，屈原自述身世与抱负的长篇抒情诗。'),
    ('左传', '左丘明', '先秦', '编年体史书，「曹刿论战」「烛之武退秦师」出自其中。'),
    ('孙子兵法', '孙武', '先秦', '现存最早的兵书，「知己知彼，百战不殆」出自其中。'),
    # 汉
    ('史记', '司马迁', '汉', '我国第一部纪传体通史，鲁迅称为「史家之绝唱，无韵之离骚」。'),
    ('汉书', '班固', '汉', '我国第一部纪传体断代史，记西汉一朝。'),
    ('过秦论', '贾谊', '汉', '总结秦亡教训的政论文，「仁义不施而攻守之势异也」。'),
    ('孔雀东南飞', '佚名', '汉', '汉乐府长篇叙事诗，焦仲卿与刘兰芝的故事。'),
    # 三国·魏晋（只出作者题，朝代有争议）
    ('出师表', '诸葛亮', '三国', '诸葛亮北伐前上给后主刘禅的表文，「鞠躬尽瘁，死而后已」。'),
    ('洛神赋', '曹植', '三国', '曹植写洛水神女的赋，顾恺之据此画《洛神赋图》。'),
    ('短歌行', '曹操', '三国', '「对酒当歌，人生几何」「周公吐哺，天下归心」。'),
    ('兰亭集序', '王羲之', '魏晋', '东晋王羲之为兰亭雅集所作序，被誉为「天下第一行书」。'),
    ('桃花源记', '陶渊明', '魏晋', '东晋陶渊明写渔人误入桃花源的故事。'),
    ('归去来兮辞', '陶渊明', '魏晋', '陶渊明辞彭泽令归田时所作，「田园将芜胡不归」。'),
    ('木兰诗', '佚名', '南北朝', '北朝乐府民歌，与《孔雀东南飞》并称「乐府双璧」。'),
    # 唐
    ('滕王阁序', '王勃', '唐', '王勃途经洪州所作，「落霞与孤鹜齐飞，秋水共长天一色」。'),
    ('师说', '韩愈', '唐', '韩愈论从师之道，「师者，所以传道受业解惑也」。'),
    ('陋室铭', '刘禹锡', '唐', '「山不在高，有仙则名；水不在深，有龙则灵」。'),
    ('阿房宫赋', '杜牧', '唐', '借秦建阿房宫讽唐敬宗大兴土木，「灭六国者六国也」。'),
    ('春江花月夜', '张若虚', '唐', '被闻一多称为「诗中的诗，顶峰上的顶峰」。'),
    ('长恨歌', '白居易', '唐', '写唐玄宗与杨贵妃故事，「在天愿作比翼鸟」。'),
    ('茅屋为秋风所破歌', '杜甫', '唐', '「安得广厦千万间，大庇天下寒士俱欢颜」。'),
    # 宋
    ('岳阳楼记', '范仲淹', '宋', '「先天下之忧而忧，后天下之乐而乐」。'),
    ('醉翁亭记', '欧阳修', '宋', '「醉翁之意不在酒，在乎山水之间也」。'),
    ('赤壁赋', '苏轼', '宋', '苏轼贬黄州时夜游赤壁所作，「寄蜉蝣于天地，渺沧海之一粟」。'),
    ('爱莲说', '周敦颐', '宋', '「出淤泥而不染，濯清涟而不妖」。'),
    ('六国论', '苏洵', '宋', '论六国破灭「弊在赂秦」。'),
    ('念奴娇·赤壁怀古', '苏轼', '宋', '「大江东去，浪淘尽，千古风流人物」。'),
    ('声声慢', '李清照', '宋', '「寻寻觅觅，冷冷清清，凄凄惨惨戚戚」。'),
    ('满江红', '岳飞', '宋', '「三十功名尘与土，八千里路云和月」。'),
    ('水调歌头', '苏轼', '宋', '「但愿人长久，千里共婵娟」。'),
    # 元
    ('窦娥冤', '关汉卿', '元', '元杂剧代表作，写窦娥蒙冤被杀的故事。'),
    ('西厢记', '王实甫', '元', '写张生与崔莺莺的爱情，「愿天下有情的都成了眷属」。'),
    ('天净沙·秋思', '马致远', '元', '「枯藤老树昏鸦，小桥流水人家，古道西风瘦马」。'),
    # 明
    ('项脊轩志', '归有光', '明', '归有光追忆旧屋与亲人的散文，「庭有枇杷树」。'),
    ('西游记', '吴承恩', '明', '唐僧师徒西天取经，四大名著之一。'),
    ('水浒传', '施耐庵', '明', '一百单八将聚义梁山，四大名著之一。'),
    ('三国演义', '罗贯中', '明', '演义体历史小说，四大名著之一。'),
    ('牡丹亭', '汤显祖', '明', '写杜丽娘与柳梦梅，「情不知所起，一往而深」。'),
    ('本草纲目', '李时珍', '明', '李时珍历时二十七年编成的药物学巨著。'),
    ('天工开物', '宋应星', '明', '中国古代农业与手工业技术的总结性著作。'),
    ('徐霞客游记', '徐霞客', '明', '徐霞客三十余年游历山川的考察记录。'),
    # 清
    ('聊斋志异', '蒲松龄', '清', '文言短篇小说集，写狐鬼花妖寄托孤愤。'),
    ('红楼梦', '曹雪芹', '清', '以贾府盛衰写宝黛爱情，四大名著之一。'),
    ('儒林外史', '吴敬梓', '清', '讽刺科举制度的长篇小说，「范进中举」出自其中。'),
    ('阅微草堂笔记', '纪昀', '清', '纪晓岚所著文言笔记小说。'),
]

DYNASTIES = ['先秦', '汉', '唐', '宋', '元', '明', '清']
# 三国/魏晋/南北朝的作品只出作者题
NO_DYNASTY_Q = {'三国', '魏晋', '南北朝'}


class Gen:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.n = 0

    def _mk(self, stem, ans, distract, expl, diff=1):
        opts = list(distract) + [ans]
        self.rng.shuffle(opts)
        self.n += 1
        return dict(id='cl-%04d' % self.n, t='opt', topic='古文', stem=stem,
                    opts=opts, ans='ABCD'[opts.index(ans)], expl=expl, diff=diff)

    def author(self, i):
        title, author, dyn, note = WORKS[i]
        if author in ('佚名', ''):
            return None      # 「作者是？」答「佚名」，观众会觉得是赖题
        others = list(dict.fromkeys(a for _, a, _, _ in WORKS if a != author))
        if len(others) < 3:
            return None
        return self._mk('《%s》的作者是？' % title, author,
                        self.rng.sample(others, 3),
                        '%s，%s。%s' % (author, dyn, note), diff=1)

    def dynasty(self, i):
        title, author, dyn, note = WORKS[i]
        if dyn in NO_DYNASTY_Q:
            return None
        ds = [d for d in DYNASTIES if d != dyn]
        lab = dyn if dyn == '先秦' else dyn + '代'
        return self._mk('《%s》是哪个朝代的作品？' % title, dyn,
                        self.rng.sample(ds, 3),
                        ('《%s》是%s的作品，作者不详。%s' % (title, lab, note)) if author == '佚名'
                        else ('《%s》为%s%s的作品。%s' % (title, lab, author, note)), diff=2)

    def by_dynasty(self, dyn, k=3):
        """反向问：「以下哪部作品出自宋代」。"""
        mine = [(t, a, n) for t, a, d, n in WORKS if d == dyn]
        others = [t for t, a, d, n in WORKS if d != dyn and d not in NO_DYNASTY_Q]
        if not mine or len(others) < 3:
            return None
        t, a, note = self.rng.choice(mine)
        lab = dyn if dyn == '先秦' else dyn + '代'   # 「出自唐」是病句
        return self._mk('以下哪部作品出自%s？' % lab, t,
                        self.rng.sample(others, 3),
                        ('《%s》是%s的作品，作者不详。%s' % (t, lab, note)) if a == '佚名'
                        else ('《%s》是%s%s的作品。%s' % (t, lab, a, note)), diff=2)

    def by_author(self, author):
        mine = [t for t, a, d, n in WORKS if a == author]
        others = [t for t, a, d, n in WORKS if a != author]
        if not mine or len(others) < 3:
            return None
        pick = self.rng.choice(mine)
        note = [n for t, a, d, n in WORKS if t == pick][0]
        return self._mk('以下哪部作品是%s写的？' % author, pick,
                        self.rng.sample(others, 3), note, diff=2)


def build(seed=0):
    g = Gen(seed)
    out = []
    for i in range(len(WORKS)):
        r = g.author(i)
        if r:
            out.append(r)
    for i in range(len(WORKS)):
        r = g.dynasty(i)
        if r:
            out.append(r)
    for dyn in DYNASTIES:
        r = g.by_dynasty(dyn)
        if r:
            out.append(r)
    for a in dict.fromkeys(a for _, a, _, _ in WORKS):
        r = g.by_author(a)
        if r:
            out.append(r)

    seen, uniq = set(), []
    for x in out:
        if not x or x['stem'] in seen:
            continue
        seen.add(x['stem'])
        uniq.append(x)
    return uniq


def main():
    items = build()
    for x in items[:16]:
        print('%s' % x['stem'])
        print('   ' + '  '.join('%s.%s' % (k, v) for k, v in zip('ABCD', x['opts'])))
        print('   答案 %s ｜ %s' % (x['ans'], x['expl']))
    rows = [dict(id=x['id'], src='古文', mod='名篇', topic='古文', stem=x['stem'],
                 opts=[{'k': 'ABCD'[j], 'v': v} for j, v in enumerate(x['opts'])],
                 ans=x['ans'], expl=x['expl'], neg=False, year='', region='',
                 diff=x['diff']) for x in items]
    import json
    json.dump(rows, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n%d 部名篇 → %d 道题 → %s' % (len(WORKS), len(rows), OUT))
    print('题量分布', dict(collections.Counter(
        '作者' if x['stem'].endswith('的作者是？') else
        ('朝代' if '哪个朝代' in x['stem'] else '反向') for x in items)))


if __name__ == '__main__':
    main()
