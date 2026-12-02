#!/usr/bin/env python3
"""移籍の噂の選手（meta.json の g が「他クラブ選手・移籍候補」）のプロフィールを rumors.json に書き出す。

出典は英語版 Wikipedia の選手ページ冒頭の情報欄（Infobox football biography）。キー不要。tools/now_club.py の読み取りを使い回す。
  b … 生年月日（YYYY-MM-DD）   ht … 身長（cm）
  c / cJ … 今のクラブ（英語名／日本語名）、y … そのクラブに入った年、loan … ローン中なら所属元（parent / parentJ）
  apps / goals … 今のクラブでの通算の出場・ゴール（情報欄の値。今季だけの数字ではない）
  nat / natJ … 代表（年代別は除く）、ncaps / ngoals … フル代表の通算
  s … 今季のプレミアリーグの成績（出場時間・先発・ゴール・アシスト）。今のクラブがプレミアリーグの選手だけ、FPL（Fantasy Premier League）の公開データから入れる。
取れなかった項目は入れない（推測で埋めない）。取れなかった選手は前回の値を残す。
市場価値と、プレミアリーグ以外の今季の成績は自動で取れる元が無いので、rumorplus.json に手で入れる（README「移籍の噂の選手のプロフィール」）。
手での上書き・ページ名・日本語名は tools/rumor_profiles.json（title＝Wikipediaのページ名／ja＝クラブの日本語名を足す／natJ＝代表の日本語名／skip／fix）。
クラブの日本語名は tools/now_club.json の ja も使う。

  python3 tools/rumor_profiles.py                 # 全員を確認して rumors.json を更新
  python3 tools/rumor_profiles.py --only "Benjamin Šeško,Alexander Isak"
  python3 tools/rumor_profiles.py --dry           # 書き込まずに結果だけ表示
"""
import argparse, json, os, re, sys, time, urllib.parse
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import now_club as nc  # noqa: E402

OUT = os.path.join(ROOT, 'rumors.json')
CONF = os.path.join(HERE, 'rumor_profiles.json')
JST = timezone(timedelta(hours=9))
TARGET = '他クラブ選手・移籍候補'
JUNIOR = re.compile(r'\bU-?\d{2}\b|under-?\d{2}|Olympic|\bB\b|\bB team|\bXI\b', re.I)


def num(s):
    m = re.search(r'\d+', nc.plain(s or ''))
    return int(m.group(0)) if m else None


def birth(f):
    raw = f.get('birthdate', '')
    m = re.search(r'\|\s*(\d{4})\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})', raw)
    if m:
        return '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
    m = re.search(r'(\d{1,2}) ([A-Z][a-z]+) (\d{4})', nc.plain(raw))
    if m and m.group(2) in nc.MON:
        return '%s-%02d-%02d' % (m.group(3), nc.MON[m.group(2)], int(m.group(1)))
    m = re.search(r'([A-Z][a-z]+) (\d{1,2}), (\d{4})', nc.plain(raw))
    if m and m.group(1) in nc.MON:
        return '%s-%02d-%02d' % (m.group(3), nc.MON[m.group(1)], int(m.group(2)))
    return None


def height(f):
    raw = f.get('height', '')
    m = re.search(r'\b([12]\.\d{2})\b', raw)
    if m:
        return round(float(m.group(1)) * 100)
    m = re.search(r'\b(1[5-9]\d|2[0-2]\d)\s*cm', raw)
    return int(m.group(1)) if m else None


def parse(txt):
    f = nc.infobox(txt)
    if not f:
        return None
    b = birth(f)
    if not b:
        return None  # 選手の情報欄ではない（別人のページ）とみなす
    r = {'b': b}
    h = height(f)
    if h:
        r['ht'] = h
    cl = nc.rows(f, 'clubs', 'years')
    cur = nc.plain(f.get('currentclub', ''))
    m = re.match(r'(.+?)\s*\(\s*on loan from\s+(.+?)\s*\)\s*$', cur, re.I)
    idx = None
    if m:
        r['c'], r['parent'] = m.group(1).strip(), m.group(2).strip()
    elif cur and not re.search(r'free agent|unattached|retired', cur, re.I):
        r['c'] = cur
    else:
        opens = [(i, c, y) for i, (c, y) in enumerate(cl) if nc.is_open(y)]
        if opens:
            i, c, y = opens[-1]
            if c.startswith('→'):
                r['c'] = nc.club_name(c)
                par = [x for x in opens if not x[1].startswith('→')]
                if par:
                    r['parent'] = par[-1][1]
            else:
                r['c'] = c
    if r.get('c'):
        names = [nc.club_name(c) for c, _ in cl]
        cand = [i for i, n in enumerate(names) if n == r['c']]
        open_c = [i for i in cand if nc.is_open(cl[i][1])]
        idx = (open_c or cand or [None])[-1]
        if idx is not None:
            r['y'] = nc.first_year(cl[idx][1])
            # 情報欄の行番号は rows() が詰めて返すので、元の番号を探し直す
            ks = sorted(int(x[len('clubs'):]) for x in f if re.fullmatch(r'clubs\d+', x))
            k = ks[idx] if idx < len(ks) else None
            if k is not None and not r.get('parent'):
                a, g = num(f.get('caps%d' % k)), num(f.get('goals%d' % k))
                if a is not None:
                    r['apps'] = a
                if g is not None:
                    r['goals'] = g
    # フル代表（年代別・五輪は除く。最後の行）
    nks = sorted(int(x[len('nationalteam'):]) for x in f if re.fullmatch(r'nationalteam\d+', x))
    sen = [k for k in nks if not JUNIOR.search(nc.plain(f.get('nationalteam%d' % k, '')))]
    if sen:
        k = sen[-1]
        r['nat'] = re.sub(r'\s*national.*$', '', nc.plain(f.get('nationalteam%d' % k, '')), flags=re.I).strip()
        nc_, ng = num(f.get('nationalcaps%d' % k)), num(f.get('nationalgoals%d' % k))
        if nc_ is not None:
            r['ncaps'] = nc_
        if ng is not None:
            r['ngoals'] = ng
    return r


FPL = 'https://fantasy.premierleague.com/api/bootstrap-static/'
FPL_CLUB = {'Man City': 'Manchester City', 'Man Utd': 'Manchester United', 'Spurs': 'Tottenham Hotspur',
            "Nott'm Forest": 'Nottingham Forest', 'Newcastle': 'Newcastle United', 'Leeds': 'Leeds United',
            'Brighton': 'Brighton & Hove Albion', 'West Ham': 'West Ham United', 'Wolves': 'Wolverhampton Wanderers'}


def fold(s):
    import unicodedata
    return re.sub(r'[^a-z ]', '', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')).strip()


def fpl_stats(out):
    """今のクラブがプレミアリーグの選手に、FPL の今季の出場時間・先発・ゴール・アシストを入れる。名前（全部の語が一致）とクラブが合う1人だけ。"""
    try:
        j = json.loads(urllib.request.urlopen(urllib.request.Request(FPL, headers=nc.UA), timeout=60).read().decode('utf-8'))
    except Exception as ex:
        print('FPL取得失敗（今季の成績は前回の値のまま）: %s' % ex, file=sys.stderr)
        return
    team = {t['id']: FPL_CLUB.get(t['name'], t['name']) for t in j['teams']}
    gw = next((e['id'] for e in j['events'] if e.get('is_current')), None)
    for e, r in out.items():
        r.pop('s', None)
        club = r.get('c')
        if not club:
            continue
        want = set(fold(e).split())
        hit = [x for x in j['elements'] if set(fold(x['first_name'] + ' ' + x['second_name']).split()) <= want
               and fold(x['second_name']).split()[-1] in want and (team[x['team']] == club or team[x['team']] in club or club in team[x['team']])]
        if len(hit) == 1:
            x = hit[0]
            r['s'] = {'lg': 'Premier League', 'min': x['minutes'], 'st': x.get('starts'), 'g': x['goals_scored'], 'a': x['assists'], 'gw': gw, 'src': 'FPL'}
        elif len(hit) > 1:
            print('FPLで複数一致のため入れない: %s' % e, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    conf = json.load(open(CONF, encoding='utf-8')) if os.path.exists(CONF) else {}
    nconf = json.load(open(nc.CONF, encoding='utf-8'))
    title, skip, fix, natJ = conf.get('title', {}), set(conf.get('skip', [])), conf.get('fix', {}), conf.get('natJ', {})
    ja = dict(nconf.get('ja', {}))
    ja.update(conf.get('ja', {}))
    people = [p for p in json.load(open(os.path.join(ROOT, 'meta.json'), encoding='utf-8'))['people'] if p.get('g') == TARGET]
    only = [x.strip() for x in a.only.split(',') if x.strip()]
    old, prev_asof = {}, ''
    if os.path.exists(OUT):
        j = json.load(open(OUT, encoding='utf-8'))
        old, prev_asof = j.get('players', {}), j.get('asof', '')
    out, bad = {}, []
    for p in people:
        e = p['e']
        if e in skip:
            continue
        if only and e not in only:
            if e in old:
                out[e] = old[e]
            continue
        t = title.get(e, e)
        try:
            txt = nc.fetch(t)
            r = parse(txt) if txt else None
        except Exception as ex:
            r = None
            print('取得失敗 %s: %s' % (e, ex), file=sys.stderr)
        if not r:
            bad.append(e)
            if e in old:
                out[e] = old[e]
            continue
        r['u'] = 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(t.replace(' ', '_'))
        out[e] = r
        time.sleep(1.5)
    fpl_stats(out)
    miss = set()
    for e, r in out.items():
        for k in [k for k in r if k.endswith('J')]:
            del r[k]
        r.update(fix.get(e, {}))
        for k in ('c', 'parent'):
            v = r.get(k)
            if v and k + 'J' not in r:
                if v in ja:
                    r[k + 'J'] = ja[v]
                else:
                    miss.add(v)
        if r.get('nat') and 'natJ' not in r:
            if r['nat'] in natJ:
                r['natJ'] = natJ[r['nat']]
            else:
                miss.add('代表: ' + r['nat'])
    for e in sorted(out):
        r = out[e]
        print('%-26s %s %3s | %-22s %s %s | %s %s/%s%s' % (e, r.get('b'), r.get('ht', '-'), r.get('c'), r.get('y', ''), ('(loan from %s)' % r['parent']) if r.get('parent') else '', r.get('nat'), r.get('ncaps'), r.get('ngoals'), (' | FPL %s分 先発%s %sG %sA' % (r['s']['min'], r['s']['st'], r['s']['g'], r['s']['a'])) if r.get('s') else ''))
    if bad:
        print('\n取れなかった選手（ページ名を tools/rumor_profiles.json の title に足す）: ' + ', '.join(bad))
    if miss:
        print('\n日本語名が無いもの（tools/rumor_profiles.json の ja / natJ に足す）: ' + ', '.join(sorted(miss)))
    if a.dry:
        return
    today = datetime.now(JST).date()
    j = {'asof': today.strftime('%Y-%m-%d'), 'players': out}
    try:
        same = json.load(open(OUT, encoding='utf-8')).get('players') == out
        age = (today - datetime.strptime(prev_asof, '%Y-%m-%d').date()).days
    except Exception:
        same, age = False, 99
    if same and age < 7:
        print('\n変化なし')
        return
    json.dump(j, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('\n書き込み: %s（%d人）' % (OUT, len(out)))


if __name__ == '__main__':
    main()
