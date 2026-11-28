#!/usr/bin/env python3
"""選手のプロキャリア通算（クラブ・シーズン・大会別の出場とゴール）を careerstats.json に書く。

出典は英語版 Wikipedia の各選手ページ「Career statistics > Club」の表
（Appearances and goals by club, season and competition）。文章は取り込まず、数字だけを使う。

  python3 tools/career_stats.py                 # profiles.json の全選手を取得して careerstats.json を更新
  python3 tools/career_stats.py --cache DIR     # DIR にあるページ（<名前>.txt）を使い、無ければ取得して置く
  python3 tools/career_stats.py --check         # 書き込まず、検算の結果だけ出す

検算：各行の大会別の数字の合計が「Total」列と合うこと、過去のクラブの「Total」行と行の合計が合うことを選手ごとに確かめる。
合わない選手は careerstats.json に入れない（サイトでは過去シーズン・通算を出さない）。
いまのクラブの合計と「Career total」の行は、ページ側の更新遅れで食い違うことがあるので注意だけ出す。
欧州大会の内訳（CL・EL・ECLなど）は表の脚注から読む。読めなかった行は内訳なしの「欧州大会」として持つ。

アシストは Wikipedia の表にないので、プレミアリーグ公式サイト（premierleague.com）の選手スタッツから取る。
公式にあるのはイングランドの大会（リーグ・FAカップ・リーグカップなど）とUEFAの大会（CL・EL・ECL）が中心で、
他国のリーグは一部だけ。シーズン×区分ごとに、出場とゴールが表と一致するときだけ as（{開幕年: {区分: アシスト}}）に入れる。
合わない・公式にない区分は入れない（サイトでは「–」）。選手IDは FPL の公開データの code を使う。

先発と出場時間（分）も同じ公式スタッツ（starts / timePlayed）から、同じ条件（出場とゴールが表と一致）で
pt（{開幕年: {区分: [先発, 分]}}）に入れる。公式に記録のない項目は null（サイトでは「–」）。
公式スタッツにはコミュニティ・シールドがないので、アーセナルでその1試合だけ「国内カップ・その他」が合わないシーズンは、
ESPN の公開データ（その試合の summary の rosters。tools/lineup.py と同じ）で先発と分を足して pt に入れる（アシストは足さない）。
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {'User-Agent': 'football-stats-reader/1.0 (occasional script; python-urllib)'}
RAW = 'https://en.wikipedia.org/w/index.php?'
# profiles.json の名前とページ名が違う選手
TITLE = {'Ben White': 'Ben White (footballer)'}
# FPL での登録名が違う選手
FPLNAME = {'Ben White': 'Benjamin White'}
JST = timezone(timedelta(hours=9))

NUMW = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
        'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
        'eighteen': 18, 'nineteen': 19, 'twenty': 20, 'a': 1, 'an': 1, 'no': 0}
# 欧州大会の分類（脚注の文から）
EURO = [('cl', r'UEFA Champions League|Champions League|European Cup'), ('el', r'UEFA Europa League|Europa League|UEFA Cup'),
        ('ecl', r'UEFA (?:Europa )?Conference League|Conference League'), ('usc', r'UEFA Super Cup'),
        ('yl', r'UEFA Youth League'), ('lib', r'Copa Libertadores'), ('sud', r'Copa Sudamericana')]


def fetch(title):
    u = RAW + urllib.parse.urlencode({'title': title.replace(' ', '_'), 'action': 'raw'})
    for k in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode('utf-8')
        except Exception as e:  # 混雑時は少し待ってやり直す
            err = e
            time.sleep(4 + 4 * k)
    raise err


def strip_tpl(s):
    """入れ子のテンプレートを内側から外す。nowrap/small などは中身を残す。"""
    for _ in range(20):
        m = re.search(r'\{\{([^{}]*)\}\}', s)
        if not m:
            break
        body = m.group(1)
        name = body.split('|')[0].strip().lower()
        if name in ('nowrap', 'small', 'nobr', 'abbr', 'sort', 'sortname'):
            keep = body.split('|')[1] if '|' in body else ''
        elif name in ('dash', 'snd', 'spnd', 'ndash', 'en dash'):
            keep = ' – '
        elif name in ('0',):
            keep = ''
        else:
            keep = ''
        s = s[:m.start()] + keep + s[m.end():]
    return s


def clean(text):
    """表の部分から、参照・リンク・テンプレートを外す。脚注（efn）は «n» の印に置き換えて別に返す。"""
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'<ref[^>]*/>', '', text)
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.S)
    notes, named = [], {}

    def efn(m):
        body = m.group(1)
        parts = [p.strip() for p in re.split(r'\|(?![^\[]*\]\])', body)]
        nm = None
        txt = None
        for p in parts[1:]:
            mm = re.match(r'name\s*=\s*"?([^"]+?)"?$', p)
            if mm:
                nm = mm.group(1).strip()
            elif re.match(r'(group|reference)\s*=', p):
                continue
            else:
                txt = p if txt is None else txt + '|' + p
        if txt is not None:
            txt = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', txt)
            if nm:
                named[nm] = txt
        elif nm is not None:
            txt = ('@', nm)
        notes.append(txt)
        return '«%d»' % (len(notes) - 1)

    # efn の中に別のテンプレートが入ることがあるので、内側のテンプレートを先に外してから拾う
    for _ in range(5):
        text2 = re.sub(r'\{\{\s*(?:efn|Efn|notetag|NoteTag|refn|Refn)\s*((?:\|(?:[^{}]|\{\{[^{}]*\}\})*)?)\}\}',
                       lambda m: efn(re.match(r'(.*)', 'efn' + strip_tpl(m.group(1)), re.S)), text, flags=re.S)
        if text2 == text:
            break
        text = text2
    notes = [named.get(n[1], '') if isinstance(n, tuple) else n for n in notes]
    text = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', text)
    text = strip_tpl(text)
    text = re.sub(r"'{2,}", '', text)
    text = re.sub(r'<br\s*/?>', ' ', text)
    text = re.sub(r'<[^>]+>', '', text)
    return text, notes


def club_table(txt):
    i = txt.find('areer statistics')
    if i < 0:
        return None
    sec = txt[i:]
    j = sec.find('===Club')
    if j < 0:
        j = sec.find('=== Club')
    if j >= 0:
        sec = sec[j:]
    a = sec.find('{|')
    b = sec.find('\n|}', a)
    if a < 0 or b < 0:
        return None
    up = re.search(r'\{\{\s*[Uu]pdated\s*\|([^}]*)\}\}', sec[:a])
    return sec[a:b], (up.group(1).strip() if up else '')


def grid(tbl):
    """wikitable を、rowspan/colspan を展開した2次元の表にする。各セルは (文字, 見出しか)。"""
    rows = re.split(r'\n\|-[^\n]*', tbl)
    out, carry = [], {}
    for r in rows:
        cells = []
        for line in r.split('\n'):
            if not line or line.startswith('{|') or line.startswith('|+') or line.startswith('|}'):
                continue
            if line[0] not in '|!':
                if cells:
                    cells[-1] = (cells[-1][0] + ' ' + line, cells[-1][1], cells[-1][2])
                continue
            hd = line[0] == '!'
            for c in re.split(r'\|\||!!', line[1:]):
                attr = ''
                if '|' in c:
                    a, rest = c.split('|', 1)
                    if re.search(r'(rowspan|colspan|style|align|scope|class|width)\s*=', a):
                        attr, c = a, rest
                cells.append((c.strip(), hd, attr))
        if not cells:
            continue
        row, k = [], 0
        ci = 0
        while ci < len(cells) or k in carry:
            if k in carry:
                v, n = carry[k]
                row.append(v)
                if n <= 1:
                    del carry[k]
                else:
                    carry[k] = (v, n - 1)
                k += 1
                continue
            c, hd, attr = cells[ci]
            ci += 1
            rs = re.search(r'rowspan\s*=\s*"?(\d+)', attr)
            cs = re.search(r'colspan\s*=\s*"?(\d+)', attr)
            rs = int(rs.group(1)) if rs else 1
            cs = int(cs.group(1)) if cs else 1
            for _ in range(cs):
                while k in carry:  # 途中に上からの結合セルが挟まる場合
                    v, n = carry[k]
                    row.append(v)
                    if n <= 1:
                        del carry[k]
                    else:
                        carry[k] = (v, n - 1)
                    k += 1
                row.append((c, hd))
                if rs > 1:
                    carry[k] = ((c, hd), rs - 1)
                k += 1
        out.append(row)
    return out


def num(s):
    s = re.sub(r'«\d+»', '', s).strip()
    s = s.replace(',', '')
    if s in ('', '—', '–', '-', '−'):
        return 0
    m = re.match(r'^(\d+)', s)
    return int(m.group(1)) if m else None


def kind(h):
    h = h.lower()
    if 'league cup' in h or 'efl cup' in h or 'coupe de la ligue' in h or 'taça da liga' in h or 'taca da liga' in h:
        return 'lc'
    if h.startswith('league') or h in ('liga', 'division'):
        return 'lg'
    if 'europe' in h or 'continental' in h or 'uefa' in h or 'international' in h:
        return 'eu'
    if 'total' in h:
        return 'tot'
    if 'other' in h:
        return 'ot'
    if 'cup' in h or 'copa' in h or 'coupe' in h or 'pokal' in h or 'coppa' in h or 'taça' in h or 'beker' in h or 'cupen' in h or 'state league' in h:
        return 'nc' if 'state league' not in h else 'ot'
    return None


def euro_split(a, g, texts):
    """欧州大会のセル（出場 a・ゴール g）を脚注から大会別に分ける。分けられなければ None。"""
    texts = [t for t in texts if t]
    if not a and not g:
        return {}
    if not texts:
        return None
    t = ' '.join(texts)
    found = []
    for key, rx in EURO:
        if re.search(rx, t):
            found.append(key)
    # 「Conference League」は「Europa League」の一部と重なって数えないようにする
    if 'ecl' in found and 'el' in found and not re.search(r'UEFA Europa League(?! Conference)|Europa League(?! Conference)|UEFA Cup', re.sub(r'UEFA Europa Conference League', '', t)):
        found.remove('el')
    if len(found) == 1:
        return {found[0]: [a, g]}
    if not found:
        return None
    res = {}
    seg = re.findall(r'(\w+) appearances?(?:\s*(?:and|,)\s*(\w+) goals?)?\s+in (?:the )?((?:UEFA |European )[A-Za-z ]+?(?:League|Cup))', t, flags=re.I)
    for n, gg, comp in seg:
        key = next((k for k, rx in EURO if k != 'el' and re.fullmatch(rx, comp)), None) or next((k for k, rx in EURO if re.fullmatch(rx, comp)), None)
        n1 = NUMW.get(n.lower(), int(n) if n.isdigit() else None)
        g1 = 0 if not gg else NUMW.get(gg.lower(), int(gg) if gg.isdigit() else None)
        if key is None or n1 is None or g1 is None:
            return None
        res[key] = [res.get(key, [0, 0])[0] + n1, res.get(key, [0, 0])[1] + g1]
    if res and sum(v[0] for v in res.values()) == a and sum(v[1] for v in res.values()) == g:
        return res
    return None


def parse(txt):
    """→ (rows, asof, problems)。rows＝[{y, club, loan, div, lg, nc, lc, eu, ot, tot, eus}]（各値は [出場, ゴール]）"""
    ct = club_table(txt)
    if not ct:
        return None, '', ['Club の表が見つからない']
    raw, asof = ct
    text, notes = clean(raw.replace('|||', '||'))
    G = grid(text)
    note_of = lambda s: [notes[int(k)] for k in re.findall(r'«(\d+)»', s)]
    plain = lambda s: re.sub(r'«\d+»', '', s).strip()
    # 見出し2行
    h1, h2 = G[0], G[1]
    n = max(len(h1), len(h2))
    cols = []
    for k in range(n):
        a = plain(h1[k][0]) if k < len(h1) else ''
        b = plain(h2[k][0]) if k < len(h2) else ''
        cols.append((a, b))
    idx = {}
    for k, (a, b) in enumerate(cols):
        kd = kind(a)
        if kd is None:
            continue
        bl = b.lower()
        if kd == 'lg' and bl.startswith('div'):
            idx['div'] = k
        elif bl.startswith('app'):
            idx.setdefault((kd, 'a'), []).append(k)
        elif bl.startswith('goal'):
            idx.setdefault((kd, 'g'), []).append(k)
    prob = []
    if ('tot', 'a') not in idx or ('lg', 'a') not in idx:
        return None, asof, ['表の見出しが読めない: %r' % cols]
    unknown = [a for a, b in cols[2:] if kind(a) is None]
    if unknown:
        prob.append('分類できない列: %r' % sorted(set(unknown)))
    rows, raws, totals, career = [], [], {}, None
    for r in G[2:]:
        if len(r) < n:
            r = r + [('', False)] * (n - len(r))
        c0, c1 = plain(r[0][0]), plain(r[1][0])
        val = {}
        bad = False
        for kd in ('lg', 'nc', 'lc', 'eu', 'ot', 'tot'):
            a = g = 0
            for k in idx.get((kd, 'a'), []):
                v = num(r[k][0]); bad |= v is None; a += v or 0
            for k in idx.get((kd, 'g'), []):
                v = num(r[k][0]); bad |= v is None; g += v or 0
            val[kd] = [a, g]
        if re.match(r'career total', c0, re.I):
            career = val
            continue
        if re.search(r'\btotal\b', c1, re.I) or re.match(r'total', c0, re.I):
            totals[c0 if not re.match(r'total', c0, re.I) else '?'] = val
            continue
        m = re.match(r'^(\d{4})(?:[–\-/](\d{2,4}))?', c1)
        if not m:
            prob.append('シーズンが読めない行: %r %r' % (c0, c1))
            continue
        if bad:
            prob.append('数字が読めない行: %s %s' % (c0, c1))
        loan = bool(re.search(r'\(loan\)', c0, re.I))
        club = re.sub(r'\s*\(loan\)', '', c0, flags=re.I).strip()
        eu_notes = []
        for k in idx.get(('eu', 'a'), []) + idx.get(('eu', 'g'), []):
            eu_notes += note_of(r[k][0])
        eus = euro_split(val['eu'][0], val['eu'][1], eu_notes)
        if eus is None:
            prob.append('欧州大会の内訳が読めない: %s %s %r' % (club, c1, eu_notes))
        raws.append(c0)
        row = {'y': int(m.group(1)), 's': c1.split(' ')[0], 'club': club, 'div': plain(r[idx['div']][0]) if 'div' in idx else ''}
        if loan:
            row['loan'] = 1
        for kd in ('lg', 'nc', 'lc', 'eu', 'ot', 'tot'):
            row[kd] = val[kd]
        if eus:
            row['eus'] = eus
        rows.append(row)
    # 検算
    ok = True
    for r in rows:
        s = [sum(r[k][i] for k in ('lg', 'nc', 'lc', 'eu', 'ot')) for i in (0, 1)]
        if s != r['tot']:
            prob.append('行の合計が合わない: %s %s %r≠%r' % (r['club'], r['s'], s, r['tot'])); ok = False
    # クラブごとの「Total」の行と照らす。いまのクラブ（最後の行のクラブ）は今季分の更新途中で食い違うことがあり、
    # 今季分はサイトの試合データを使うので、注意だけ出す。過去のクラブで合わなければ取り込まない。
    cur = raws[-1] if raws else ''
    base = lambda c: re.sub(r'\s*\(loan\)', '', c, flags=re.I).strip()
    for club, tv in totals.items():
        # 合計行は、ローン期間を含めて書くページと、含めずに書くページがある。どちらかと合えばよい
        sets = [[r for r, c in zip(rows, raws) if c == club], [r for r, c in zip(rows, raws) if base(c) == base(club)]]
        if not sets[1]:
            continue
        diff = None
        for mine in sets:
            d = [(kd, [sum(r[kd][i] for r in mine) for i in (0, 1)], tv[kd]) for kd in ('lg', 'nc', 'lc', 'eu', 'ot', 'tot')]
            d = [x for x in d if x[1] != x[2]]
            if not d:
                diff = None
                break
            diff = diff or d
        for kd, s, t in diff or []:
            prob.append('%sクラブ合計が合わない(%s %s): 行の合計%r≠表%r' % ('（注意）' if base(club) == base(cur) else '', club, kd, s, t))
            if base(club) != base(cur):
                ok = False
    # 「Career total」の行は更新が遅れていることが多いので、注意だけ
    if career is not None:
        for kd in ('lg', 'nc', 'lc', 'eu', 'ot', 'tot'):
            s = [sum(r[kd][i] for r in rows) for i in (0, 1)]
            if s != career[kd]:
                prob.append('（注意）Career total の行と合わない(%s): 行の合計%r≠表%r' % (kd, s, career[kd]))
    return (rows if ok else None), asof, prob


FPL = 'https://fantasy.premierleague.com/api/'


def norm(x):
    import unicodedata
    x = x.replace('ø', 'o').replace('Ø', 'O').replace('ß', 'ss')
    return ''.join(c for c in unicodedata.normalize('NFD', x) if unicodedata.category(c) != 'Mn').lower().replace('-', ' ')


PLAPI = 'https://sdp-prem-prod.premier-league-prod.pulselive.com/api'
# プレミアリーグ公式サイトのスタッツ（Opta）の大会ID → このファイルの区分（index.html の crParts() と同じ分け方）
# pl＝プレミアリーグ / lg＝その他のリーグ / cl・el・ecl＝UEFAの大会 / cup＝国内カップ・その他。ユース・親善試合は使わない
PLCOMP = {'8': 'pl', '10': 'lg', '11': 'lg', '12': 'lg', '89': 'lg', '14': 'lg', '23': 'lg', '112': 'lg', '5': 'cl', '6': 'el', '524': 'el',
          '1125': 'ecl', '1': 'cup', '2': 'cup', '38': 'cup', '7': 'cup', '331': 'cup', '168': 'cup', '174': 'cup', '335': 'cup'}


def getj(u):
    for k in range(3):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code == 404 or k == 1:
                raise
            err = e
            time.sleep(3)
        except Exception as e:
            err = e
            time.sleep(3 + 3 * k)
    raise err


def pl_ids(names):
    """プレミアリーグ公式の選手ID（FPL の code と同じ番号）。FPLに今いる選手の分だけ分かる。"""
    out = {}
    try:
        els = [x for x in getj(FPL + 'bootstrap-static/')['elements'] if x.get('team_code') == 3]
    except Exception as e:
        print('FPL が読めない: %s' % e)
        return out
    for e in names:
        t = set(norm(FPLNAME.get(e, e)).split())
        full = lambda x: set(norm(x['first_name'] + ' ' + x['second_name']).split())
        hit = [x for x in els if t <= full(x) or full(x) <= t]
        if not hit:
            hit = [x for x in els if set(norm(x['web_name']).replace('.', ' ').split()) <= t and norm(x['first_name']).split()[0] in t]
        if len(hit) != 1:
            print('     - 公式IDが分からない: %s (%d件)' % (e, len(hit)))
            continue
        out[e] = hit[0]['code']
    return out


def official(pid, cache):
    """公式サイトのスタッツ → {開幕年: {区分: [出場, ゴール, アシスト, 先発, 分]}}（先発・分は記録がなければ None）。
    cache があれば1選手1ファイルで保存して使い回す。"""
    fn = cache and os.path.join(cache, 'pl_%d.json' % pid)
    if fn and os.path.exists(fn):
        raw = json.load(open(fn, encoding='utf-8'))
        if any(len(x) < 7 for x in raw):  # 先発・分を持たない古い形の保存は取り直す
            raw = None
    else:
        raw = None
    if raw is None:
        raw = []
        for x in getj(PLAPI + '/v1/players/%d' % pid):
            c, y = x['id']['competitionId'], x['id']['seasonId']
            if c not in PLCOMP:
                continue
            st = None
            for ver in ('v1', 'v2'):  # v1 が失敗するシーズンがあるので、そのときは v2 を読む
                try:
                    st = getj(PLAPI + '/%s/competitions/%s/seasons/%s/players/%d/stats' % (ver, c, y, pid)).get('stats') or {}
                    break
                except urllib.error.HTTPError as x:
                    if x.code == 404:  # そのシーズン・大会の記録なし
                        break
                    code = x.code
            if st is None:
                if ver == 'v2':  # 読めなかった区分は入れない（下で出場数が合わず落ちる）
                    print('     - 公式スタッツの一部が読めない: %d %s %s (%s)' % (pid, c, y, code))
                continue
            raw.append([c, int(y), int(st.get('gamesPlayed') or 0), int(st.get('goals') or 0), int(st.get('goalAssists') or 0),
                        int(st.get('starts') or 0) if st.get('timePlayed') is not None else None, int(st['timePlayed']) if st.get('timePlayed') is not None else None])  # 先発0回は starts の項目自体がない
            time.sleep(0.2)
        if fn:
            json.dump(raw, open(fn, 'w', encoding='utf-8'))
    out = {}
    for c, y, ap, g, a_, st, mn in raw:
        t = out.setdefault(y, {}).setdefault(PLCOMP[c], [0, 0, 0, 0, 0])
        t[0] += ap; t[1] += g; t[2] += a_
        if not ap:
            continue
        if st is None and mn is not None:  # 先発0回は starts の項目自体がない
            st = 0
        # 出場のある大会で先発・分の記録が欠けていたら、その区分は「不明」にする
        t[3] = None if st is None or t[3] is None else t[3] + st
        t[4] = None if mn is None or t[4] is None else t[4] + mn
    return out


ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.charity/'
_shield = {}


def shield(y):
    """その年のコミュニティ・シールドのアーセナルの出場選手 {名前(norm): [先発, 分, ゴール]}。試合がない・読めない年は {}。
    分はサイトの試合データと同じ数え方（追加時間は含めない。46分の交代は45分）。退場者のいる選手は分を None にする。"""
    if y in _shield:
        return _shield[y]
    out = {}
    try:
        ev = [e for e in getj(ESPN + 'teams/359/schedule?season=%d' % y).get('events', []) if e['competitions'][0]['status']['type'].get('completed')]
        if len(ev) == 1:
            for r in getj(ESPN + 'summary?event=' + ev[0]['id']).get('rosters', []):
                if (r.get('team') or {}).get('id') != '359':
                    continue
                for q in r.get('roster', []):
                    st = {x['name']: x.get('value') or 0 for x in q.get('stats', [])}
                    if not (q.get('starter') or q.get('subbedIn')):
                        continue
                    ms = [int(m.group(1)) for m in (re.match(r"\s*(\d+)", (pl.get('clock') or {}).get('displayValue') or '') for pl in q.get('plays', []) if pl.get('substitution')) if m]
                    ms = [45 if m == 46 else min(m, 90) for m in ms]
                    n = 1 + bool(q.get('starter') and q.get('subbedOut')) if q.get('subbedIn') else int(bool(q.get('subbedOut')))
                    if q.get('starter'):
                        mn = ms[0] if q.get('subbedOut') and len(ms) == 1 else (90 if not q.get('subbedOut') else None)
                    else:
                        mn = max((ms[1] if q.get('subbedOut') else 90) - ms[0], 1) if len(ms) == (2 if q.get('subbedOut') else 1) else None
                    if st.get('redCards'):
                        mn = None
                    out[norm(q['athlete']['displayName'])] = [int(bool(q.get('starter'))), mn, int(st.get('totalGoals') or 0)]
    except Exception as e:
        print('     - ESPN のコミュニティ・シールドが読めない: %d %s' % (y, e))
    _shield[y] = out
    return out


def parts(r):
    """1行を区分に分ける（index.html の crParts() と同じ）。→ {区分: [出場, ゴール]}"""
    o = {('pl' if r['div'] == 'Premier League' else 'lg'): list(r['lg'])}
    if r.get('eus'):
        for k, v in r['eus'].items():
            o[k] = list(v)
    else:
        o['eu'] = list(r['eu'])
    o['cup'] = [r['nc'][i] + r['lc'][i] + r['ot'][i] for i in (0, 1)]
    return {k: v for k, v in o.items() if v[0] or v[1]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    P = json.load(open(os.path.join(ROOT, 'profiles.json'), encoding='utf-8'))['players']
    out, bad = {}, 0
    for e in P:
        title = TITLE.get(e, e)
        fn = a.cache and os.path.join(a.cache, ''.join(c if c.isalnum() else '_' for c in e) + '.txt')
        if fn and os.path.exists(fn):
            txt = open(fn, encoding='utf-8').read()
        else:
            txt = fetch(title)
            time.sleep(1)
            if fn:
                open(fn, 'w', encoding='utf-8').write(txt)
        rows, asof, prob = parse(txt)
        hard = rows is None
        print(('NG ' if hard else 'ok ') + e + ('  （%d行・%s）' % (len(rows), asof) if rows else ''))
        for p in prob:
            print('     - ' + p)
        if hard:
            bad += 1
            continue
        out[e] = {'asof': asof, 'u': 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(title.replace(' ', '_')), 'rows': rows}
    # アシスト：公式サイトのスタッツから。シーズン×区分ごとに、出場とゴールが表と同じときだけ入れる（as＝{開幕年: {区分: アシスト}}）
    ids = pl_ids(list(out))
    for e, p in out.items():
        if e not in ids:
            continue
        try:
            O = official(ids[e], a.cache)
        except Exception as x:
            print('     - 公式スタッツが読めない: %s %s' % (e, x))
            continue
        W = {}
        for r in p['rows']:
            for k, v in parts(r).items():
                t = W.setdefault(r['y'], {}).setdefault(k, [0, 0])
                t[0] += v[0]; t[1] += v[1]
        A, T, miss, shd = {}, {}, [], []
        for y, bs in sorted(W.items()):
            for k, v in bs.items():
                o = O.get(y, {}).get(k)
                if o and o[:2] == v:
                    A.setdefault(str(y), {})[k] = o[2]
                    st, mn = o[3], o[4]
                    if st is not None and not 0 <= st <= v[0]:
                        st = None
                    if mn is not None and not (v[0] <= mn <= v[0] * 120 if v[0] else mn == 0):
                        mn = None
                    if v[0] and (st is not None or mn is not None):
                        T.setdefault(str(y), {})[k] = [st, mn]
                elif v[0] and k == 'cup':
                    # コミュニティ・シールド1試合だけの差なら、その試合を ESPN で足す（先発・分だけ）
                    rs = [r for r in p['rows'] if r['y'] == y]
                    cup2 = [sum(r['nc'][i] + r['lc'][i] for r in rs) for i in (0, 1)]
                    ot = [sum(r['ot'][i] for r in rs) for i in (0, 1)]
                    sh = shield(y).get(norm(e)) if ot[0] == 1 and all(r['club'] == 'Arsenal' for r in rs if r['ot'][0] or r['ot'][1]) else None
                    if sh and sh[2] == ot[1] and (o[:2] == cup2 if o else cup2 == [0, 0]):
                        st, mn = (o[3] if o else 0), (o[4] if o else 0)
                        st = None if st is None else st + sh[0]
                        mn = None if mn is None or sh[1] is None else mn + sh[1]
                        if st is not None or mn is not None:
                            T.setdefault(str(y), {})[k] = [st, mn]
                            shd.append(y)
                    else:
                        miss.append('%d %s 表%r 公式%r' % (y, k, v, o[:2] if o else None))
                elif v[0]:
                    miss.append('%d %s 表%r 公式%r' % (y, k, v, o[:2] if o else None))
        if A:
            p['as'] = A
        if T:
            p['pt'] = T
        n = sum(len(b) for b in W.values())
        print('   アシスト %s: %d/%d 区分・先発と分 %d/%d 区分' % (e, sum(len(b) for b in A.values()), n, sum(len(b) for b in T.values()), n)
              + ('（うちシールドを ESPN で足した年: %s）' % ', '.join(map(str, shd)) if shd else '') + ('  なし: ' + ' / '.join(miss) if miss else ''))
    if a.check:
        return 1 if bad else 0
    J = {'src': 'Wikipedia (en) “Career statistics”, CC BY-SA 4.0; assists, starts, minutes: premierleague.com (Community Shield starts/minutes: ESPN)', 't': datetime.now(JST).strftime('%Y-%m-%dT%H:%M+09:00'), 'players': out}
    with open(os.path.join(ROOT, 'careerstats.json'), 'w', encoding='utf-8') as f:
        json.dump(J, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    print('careerstats.json: %d人（読めなかった選手 %d人）' % (len(out), bad))
    return 0


if __name__ == '__main__':
    sys.exit(main())
