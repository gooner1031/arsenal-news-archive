#!/usr/bin/env python3
"""選手のプロキャリア通算（クラブ・シーズン・大会別の出場とゴール）を careerstats.json に書く。

出典は英語版 Wikipedia の各選手ページ「Career statistics > Club」の表
（Appearances and goals by club, season and competition）。文章は取り込まず、数字だけを使う。

  python3 tools/career_stats.py                 # profiles.json の全選手を取得して careerstats.json を更新
  python3 tools/career_stats.py --cache DIR     # DIR にあるページ（<名前>.txt）を使い、無ければ取得して置く
  python3 tools/career_stats.py --check         # 書き込まず、検算の結果だけ出す
  python3 tools/career_stats.py --alumni        # 元選手（nowclub.json の人）を alumnistats.json に書く（毎日の更新で自動実行）

元選手（--alumni）：nowclub.json にいる人（ローン中・過去の所属選手・OB）のうち profiles.json にいない人。
ページ名は nowclub.json の u（Wikipedia の URL）から取る。前回から版（revision）が変わったページだけ読み直し、
読み直して検算が合わなかった人は前回の値を残す。中身が変わったときだけ書き込む（t も変わらない）。アシストは入れない。

検算：各行の大会別の数字の合計が「Total」列と合うこと、過去のクラブの「Total」行と行の合計が合うことを選手ごとに確かめる。
合わない選手は careerstats.json に入れない（サイトでは過去シーズン・通算を出さない）。
いまのクラブの合計と「Career total」の行は、ページ側の更新遅れで食い違うことがあるので注意だけ出す。
欧州大会の内訳（CL・EL・ECLなど）は表の脚注から読む。読めなかった行は内訳なしの「欧州大会」として持つ。

アシストは Wikipedia の表にないので、プレミアリーグ公式サイト（premierleague.com）の選手スタッツから取る。
公式にあるのはイングランドの大会（リーグ・FAカップ・リーグカップなど）とUEFAの大会（CL・EL・ECL）が中心で、
他国のリーグは一部だけ。シーズン×区分ごとに、出場とゴールが表と一致するときだけ as（{開幕年: {区分: アシスト}}）に入れる。
合わない・公式にない区分は入れない（サイトでは「–」）。選手IDは FPL の公開データの code を使う。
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
    rows, raws, totals, career, seg = [], [], [], None, 0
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
            # 同じクラブに2回在籍したページでは「Total」の行が2つある。それぞれ、前の「Total」の行より後の行だけの合計
            totals.append((c0 if not re.match(r'total', c0, re.I) else '?', val, seg, len(rows)))
            seg = len(rows)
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
    for club, tv, s0, s1 in totals:
        # 合計行は、ローン期間を含めて書くページと、含めずに書くページがある。どちらかと合えばよい
        # 在籍が途中のローンなどで分かれているページもあるので、表全体のそのクラブの行と合ってもよい
        sets = []
        for rr in (list(zip(rows, raws))[s0:s1], list(zip(rows, raws))):
            sets += [[r for r, c in rr if c == club], [r for r, c in rr if base(c) == base(club)]]
        if not sets[3]:
            continue
        sets = [x for x in sets if x]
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
    """公式サイトのスタッツ → {開幕年: {区分: [出場, ゴール, アシスト]}}。cache があれば1選手1ファイルで保存して使い回す。"""
    fn = cache and os.path.join(cache, 'pl_%d.json' % pid)
    if fn and os.path.exists(fn):
        raw = json.load(open(fn, encoding='utf-8'))
    else:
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
            raw.append([c, int(y), int(st.get('gamesPlayed') or 0), int(st.get('goals') or 0), int(st.get('goalAssists') or 0)])
            time.sleep(0.2)
        if fn:
            json.dump(raw, open(fn, 'w', encoding='utf-8'))
    out = {}
    for c, y, ap, g, a_ in raw:
        t = out.setdefault(y, {}).setdefault(PLCOMP[c], [0, 0, 0])
        t[0] += ap; t[1] += g; t[2] += a_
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


API = 'https://en.wikipedia.org/w/api.php?'


def revisions(titles):
    """{ページ名: 最新の版番号}。50件ずつまとめて聞く。読めなければ {}。"""
    out = {}
    try:
        for k in range(0, len(titles), 50):
            part = titles[k:k + 50]
            j = getj(API + urllib.parse.urlencode({'action': 'query', 'prop': 'revisions', 'rvprop': 'ids', 'format': 'json',
                                                   'formatversion': '2', 'redirects': '1', 'titles': '|'.join(part)}))
            q = j.get('query', {})
            alias = {}
            for x in q.get('normalized', []) + q.get('redirects', []):
                alias[x['to']] = alias.get(x['from'], x['from'])
            for pg in q.get('pages', []):
                if pg.get('revisions'):
                    t = pg['title']
                    while t in alias and t not in part:
                        t = alias[t]
                    out[t] = pg['revisions'][0]['revid']
            time.sleep(1)
    except Exception as e:
        print('版番号が読めない（全員読み直す）: %s' % e)
        return {}
    return out


def alumni(a):
    """元選手のキャリア成績を alumnistats.json に書く。"""
    fn_out = os.path.join(ROOT, 'alumnistats.json')
    N = json.load(open(os.path.join(ROOT, 'nowclub.json'), encoding='utf-8'))['players']
    P = json.load(open(os.path.join(ROOT, 'profiles.json'), encoding='utf-8'))['players']
    old = json.load(open(fn_out, encoding='utf-8')) if os.path.exists(fn_out) else {'players': {}}
    prev = old.get('players', {})
    who = {e: urllib.parse.unquote(v['u'].split('/wiki/', 1)[1]).replace('_', ' ') for e, v in N.items()
           if e not in P and '/wiki/' in (v.get('u') or '')}
    revs = {} if a.cache else revisions(sorted(set(who.values())))
    out, bad, keep, new = {}, [], 0, 0
    for e, title in sorted(who.items()):
        rv = revs.get(title)
        if e in prev and rv and prev[e].get('rev') == rv:
            out[e] = prev[e]; keep += 1
            continue
        fn = a.cache and os.path.join(a.cache, ''.join(c if c.isalnum() else '_' for c in e) + '.txt')
        try:
            if fn and os.path.exists(fn):
                txt = open(fn, encoding='utf-8').read()
            else:
                txt = fetch(title)
                time.sleep(1)
                if fn:
                    open(fn, 'w', encoding='utf-8').write(txt)
        except Exception as x:
            print('NG %s  読めない: %s' % (e, x))
            if e in prev:
                out[e] = prev[e]
            continue
        rows, asof, prob = parse(txt)
        if rows is None or not rows:
            bad.append(e)
            print('NG %s%s' % (e, '（前回の値を残す）' if e in prev else ''))
            for p in prob:
                print('     - ' + p)
            if e in prev:
                out[e] = prev[e]
            continue
        d = {'asof': asof, 'u': N[e]['u'], 'rows': rows}
        if rv:
            d['rev'] = rv
        if {k: v for k, v in prev.get(e, {}).items() if k != 'rev'} != {k: v for k, v in d.items() if k != 'rev'}:
            new += 1
            print('更新 %s（%d行・%s）' % (e, len(rows), asof))
        out[e] = d
    print('alumnistats: %d人（版が同じ %d人・数字が変わった %d人・検算が合わない %d人）' % (len(out), keep, new, len(bad)))
    if a.check:
        return 0
    # クラブの日本語名（nowclub と同じ表記。tools/now_club.json の ja）。無いクラブはサイトで英語のまま出る
    ja = json.load(open(os.path.join(ROOT, 'tools', 'now_club.json'), encoding='utf-8')).get('ja', {})
    clubs = sorted({r['club'] for d in out.values() for r in d['rows']})
    J = {'note': 'tools/career_stats.py --alumni が自動で作るファイル。手で編集しない',
         'src': 'Wikipedia (en) “Career statistics”, CC BY-SA 4.0', 't': '',
         'ja': {c: ja[c] for c in clubs if c in ja}, 'players': out}
    strip = lambda D: {e: {k: v for k, v in d.items() if k != 'rev'} for e, d in D.items()}
    # 版番号だけ変わったとき（数字以外の編集）は書かない。次回また読み直す。ただし前回の版番号が無い人（初回など）がいれば書いて、次から読み直さずに済むようにする
    norev = any(d.get('rev') and not prev.get(e, {}).get('rev') for e, d in out.items())
    if strip(out) == strip(prev) and J['ja'] == old.get('ja') and not norev:
        print('変化なし')
        return 0
    J['t'] = datetime.now(JST).strftime('%Y-%m-%dT%H:%M+09:00')
    with open(fn_out, 'w', encoding='utf-8') as f:
        json.dump(J, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--alumni', action='store_true')
    a = ap.parse_args()
    if a.alumni:
        return alumni(a)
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
        A, miss = {}, []
        for y, bs in sorted(W.items()):
            for k, v in bs.items():
                o = O.get(y, {}).get(k)
                if o and o[:2] == v:
                    A.setdefault(str(y), {})[k] = o[2]
                elif v[0]:
                    miss.append('%d %s 表%r 公式%r' % (y, k, v, o[:2] if o else None))
        if A:
            p['as'] = A
        n = sum(len(b) for b in W.values())
        print('   アシスト %s: %d/%d 区分' % (e, sum(len(b) for b in A.values()), n) + ('  なし: ' + ' / '.join(miss) if miss else ''))
    if a.check:
        return 1 if bad else 0
    J = {'src': 'Wikipedia (en) “Career statistics”, CC BY-SA 4.0; assists: premierleague.com', 't': datetime.now(JST).strftime('%Y-%m-%dT%H:%M+09:00'), 'players': out}
    with open(os.path.join(ROOT, 'careerstats.json'), 'w', encoding='utf-8') as f:
        json.dump(J, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    print('careerstats.json: %d人（読めなかった選手 %d人）' % (len(out), bad))
    return 0


if __name__ == '__main__':
    sys.exit(main())
