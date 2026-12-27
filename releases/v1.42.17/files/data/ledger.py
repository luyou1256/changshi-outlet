# -*- coding: utf-8 -*-
"""期次档案：永久记录每一期出片的生成数据。

跟 history.json 的分工：
  - history.json  只留最近 30 期，喂给出题排重（滚动 30 天窗口）。
  - 本文件         一期一行、只追加，用来按期号定位、长期追溯。
      视频文件删了、历史被裁剪了，这里还在。

期号从本文件算（同主题最大期号 + 1），不按视频文件名——
用户会删视频，文件名编号会回退，档案不会。

写入时机：/generate 时先备好 pending，出片成功后 commit_pending() 才真正落盘。
试生成样题不走到 /generate，所以不会污染档案。
"""
import io
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, 'episode-ledger.jsonl')
PENDING = os.path.join(HERE, '_ledger_pending.json')
BACKUP = LEDGER + '.bak'


def load():
    """读全部档案行。坏行跳过，不让一条脏数据毁掉整个文件。"""
    out = []
    if not os.path.exists(LEDGER):
        return out
    try:
        with io.open(LEDGER, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    if isinstance(d, dict):
                        out.append(d)
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _write_all(rows):
    """整体重写，先写临时文件再替换，避免中途断电留半行。"""
    tmp = LEDGER + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, LEDGER)


def next_no(topic):
    """同主题下一期号。档案空或从没出过这个主题就是 1。"""
    topic = (topic or '').strip()
    mx = 0
    for r in load():
        if (r.get('topic') or '').strip() == topic:
            try:
                mx = max(mx, int(r.get('no') or 0))
            except (TypeError, ValueError):
                pass
    return mx + 1


def find(key='', video='', topic=''):
    """按期 key 定位。

    2026-12-19 起不再按视频文件名（basename）匹配：视频统一叫 视频.mp4，
    同主题旧片也叫「主题01.mp4」，按名字找会撞车——同主题第二次出片
    被当成重生成，期号一直停在第 1 期、文件夹互相覆盖。
    只在传入带目录的相对路径（如「03、抗日战争（20261219）/视频.mp4」）
    且完整相等时才按路径兜底。
    """
    key = str(key or '').strip()
    video = (video or '').replace('\\', '/').strip()
    rows = load()
    if key:
        for i, r in enumerate(rows):
            if str(r.get('key') or '') == key:
                return i, r
    if video and '/' in video:
        for i, r in enumerate(rows):
            if (r.get('video') or '').replace('\\', '/') == video:
                return i, r
    return -1, None


def save_pending(data):
    """出片请求时备好这一期的数据，等成功再落盘。"""
    d = dict(data or {})
    d['pending_ts'] = time.time()
    with io.open(PENDING, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    return d


def read_pending():
    try:
        with io.open(PENDING, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def clear_pending():
    try:
        os.remove(PENDING)
    except OSError:
        pass


def commit_pending():
    """出片成功后调用。按 key/video 找到就更新那行（重生成），否则追加新期。

    返回 (期号, 是否新增)。失败返回 (0, False)。
    """
    d = read_pending()
    if not d.get('topic'):
        return 0, False
    rows = load()
    i, old = find(d.get('key'), d.get('video'), d.get('topic'))
    now = time.time()
    if old:
        no = int(old.get('no') or 1)
        merged = dict(old)
        merged.update({k: v for k, v in d.items() if v is not None and k != 'pending_ts'})
        merged['no'] = no
        merged['regenerated_at'] = now
        if 'ts' not in merged or not merged['ts']:
            merged['ts'] = old.get('ts') or now
        rows[i] = merged
        added = False
    else:
        no = int(d.get('no') or next_no(d.get('topic')))
        rec = dict(d)
        rec.pop('pending_ts', None)
        rec['no'] = no
        rec.setdefault('ts', now)
        rows.append(rec)
        added = True
    # 留一份旧档案，免得改坏了没处找
    if os.path.exists(LEDGER):
        try:
            with io.open(LEDGER, encoding='utf-8') as src, io.open(BACKUP, 'w', encoding='utf-8') as dst:
                dst.write(src.read())
        except Exception:
            pass
    _write_all(rows)
    clear_pending()
    return no, added


def update_caption(key, cap):
    """文案是出片后另生成的，生成完回填到档案对应那期。返回是否命中。"""
    key = str(key or '').strip()
    if not key:
        return False
    rows = load()
    hit = False
    for r in rows:
        if str(r.get('key') or '') == key:
            r['caption'] = cap
            hit = True
            break
    if hit:
        _write_all(rows)
    return hit


def seed_from_history(history=None):
    """把恢复的旧期录入档案，各记第 1 期。已存在的跳过，可重复跑。"""
    if history is None:
        try:
            with io.open(os.path.join(HERE, 'history.json'), encoding='utf-8') as f:
                history = json.load(f)
        except Exception:
            history = {}
    eps = (history or {}).get('episodes') or []
    rows = load()
    seen = {(r.get('key'), r.get('topic')) for r in rows}
    by_topic = {}
    for r in rows:
        t = (r.get('topic') or '').strip()
        by_topic[t] = max(by_topic.get(t, 0), int(r.get('no') or 0))
    added = 0
    for e in eps:
        topic = (e.get('topic') or '').strip()
        video = e.get('video') or ''
        if not topic or video.startswith('_'):
            continue                      # 测试片不入库
        key = str(e.get('key') or '')
        if (key, topic) in seen:
            continue
        by_topic[topic] = by_topic.get(topic, 0) + 1
        rows.append({
            'key': key,
            'topic': topic,
            'no': by_topic[topic],
            'ts': e.get('ts') or time.time(),
            'video': video,
            'count': e.get('count') or len(e.get('items') or []),
            'ids': e.get('ids') or [],
            'items': e.get('items') or [],
            'opening_tail': e.get('opening') or '',
            'opening_speech': '',
            'opening_cover': '',
            'caption': e.get('caption'),
            'voice': e.get('voice') or '',
            'rate': e.get('rate') or '',
            'bg': '',
            'edits': e.get('edits') or [],
            'version': '',
            'seeded': True,
        })
        seen.add((key, topic))
        added += 1
    if added:
        if os.path.exists(LEDGER):
            try:
                with io.open(LEDGER, encoding='utf-8') as src, io.open(BACKUP, 'w', encoding='utf-8') as dst:
                    dst.write(src.read())
            except Exception:
                pass
        _write_all(rows)
    return added


if __name__ == '__main__':
    rows = load()
    print('档案 %d 期' % len(rows))
    for r in rows:
        print('  %s 第%d期 %s' % (r.get('topic'), r.get('no'), r.get('video')))
