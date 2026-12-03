#!/usr/bin/env python3
"""アーセナルの 2000/01 からの公式戦の結果（シーズン別スカッドのページの「試合結果」タブ）を results.json に書く。

  python3 tools/season_results.py          # 今季だけ取り直して results.json を更新（中身が変わったときだけ書く）
  python3 tools/season_results.py --dry    # 書かずに要約だけ表示
  python3 tools/season_results.py --all    # 終わったシーズンも全部取り直し、Wikipedia と1試合ずつ突き合わせる

- 取得元は ESPN の公開データ（past.py と同じ・キー不要・非公式）。プレミアリーグ・FAカップ・リーグカップ・CL・EL・コミュニティシールド。
  00/01 だけは ESPN に無いので、Wikipedia のシーズンページの試合の表から作る。
- 正確さの確認（--all のとき）：終わったシーズンは、Wikipedia のシーズンページの試合の表と「日付（前後1日）・ホーム/アウェイ・スコア・PK」を1試合ずつ突き合わせ、
  1つでも合わない試合があるシーズンは書き換えない（前の内容を残して、合わない試合を表示する）。延長・PKの有無は両方を合わせて使う。
  ESPN に同じ試合が二重に入っているとき（09/10）は Wikipedia と合うほうを使う。Wikipedia 側の分かっている書き間違いは WIKI_FIX。
- 終わったシーズンは一度入ったら取り直さない。今季（CURRENT）だけ毎回 ESPN から取り直す（今季は突き合わせなし・終わった試合だけ）。
- 形式：seasons['2003'] = [[日付, 大会, 'H'|'A'|'N', 相手(ESPNの表記), 得点, 失点, ラウンド, 補足], ...日付順]
  大会：PL / FAC / LC / CL / EL / CS。ラウンド：'' (リーグ戦) / R2〜R5 / R32 / R16 / QF / SF / F / GS / GS2(2次リーグ) / LP / Q3 / PO、2試合制は後ろに -1 / -2。
  補足：'' / 'aet'（延長）/ 'pk4-1'（PK戦・左がアーセナル）。スコアは延長までの得点。N＝中立地（決勝・FAカップ準決勝・コミュニティシールド）。
- 相手の日本語表記は names（tools/past_names.json ＋ 下の NAMES）。無いクラブは英語のまま出る。
- 映像のリンク先（Football Archive の試合ページ）はここには入れない。fa.json（tools/fa_matches.py）を index.html が見る。
- .github/workflows/league.yml が毎日の更新のたびに実行する。results.json は手で編集しない。シーズンが替わったら CURRENT を1つ進める。
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import date, datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'results.json')
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/%s/teams/359/schedule?season=%d'   # 359 = Arsenal
WIKI = 'https://en.wikipedia.org/w/index.php?action=raw&title='
FIRST, CURRENT = 2000, 2026           # シーズンは開幕した年。CURRENT＝今季
WIKI_ONLY = {2000}                    # ESPN に無いシーズン
LG = {'eng.1': 'PL', 'eng.fa': 'FAC', 'eng.league_cup': 'LC', 'uefa.champions': 'CL', 'uefa.europa': 'EL', 'eng.charity': 'CS'}
SEC = [('community shield', 'CS'), ('premier league', 'PL'), ('fa cup', 'FAC'), ('league cup', 'LC'), ('efl cup', 'LC'), ('champions league', 'CL'), ('europa league', 'EL')]
# Wikipedia 側の分かっている書き間違い：(シーズン, 書いてある日付) → 正しい日付
WIKI_FIX = {(2002, '2002-02-18'): '2003-02-18'}       # 02/03 CL 2次リーグ アヤックス戦（年の書き間違い）
# Wikipedia の表記 → ESPN の表記（00/01 用）
WIKI_NAME = {'Lyon': 'Lyon', 'Lazio': 'Lazio', 'Valencia': 'Valencia', 'Bayern Munich': 'Bayern Munich', 'Sparta Prague': 'Sparta Prague',
             'Shakhtar Donetsk': 'Shakhtar Donetsk', 'Spartak Moscow': 'Spartak Moscow'}
# past_names.json に無い相手の日本語表記
NAMES = {'Charlton Athletic': 'チャールトン', 'Deportivo': 'デポルティーボ', 'Grimsby Town': 'グリムズビー', 'Gillingham': 'ジリンガム', 'Farnborough': 'ファーンバラ',
         'Lokomotiv Moscow': 'ロコモティフ・モスクワ', 'Rotherham United': 'ロザラム', 'Rosenborg': 'ローゼンボリ', 'FC Thun': 'トゥーン', 'Wigan Athletic': 'ウィガン',
         'Reading': 'レディング', 'Doncaster Rovers': 'ドンカスター', 'CSKA Moscow': 'CSKAモスクワ', 'FCSB': 'ステアウア・ブカレスト', 'Standard Liege': 'スタンダール・リエージュ',
         'Blackpool': 'ブラックプール', 'Braga': 'ブラガ', 'Partizan Belgrade': 'パルチザン', 'Leyton Orient': 'レイトン・オリエント', 'Shrewsbury Town': 'シュルーズベリー',
         'Bradford City': 'ブラッドフォード', 'Anderlecht': 'アンデルレヒト', 'Ludogorets Razgrad': 'ルドゴレツ', 'Sutton United': 'サットン・ユナイテッド', 'Lincoln City': 'リンカーン',
         'BATE Borisov': 'BATEボリソフ', 'Östersunds FK': 'エステルスンド', 'Vorskla': 'ヴォルスクラ', 'Vitória de Guimaraes': 'ヴィトーリア・ギマランイス', 'Rapid Vienna': 'ラピード・ウィーン',
         'Dundalk': 'ダンドーク', 'Molde': 'モルデ', 'AFC Wimbledon': 'AFCウィンブルドン', 'FC Zürich': 'チューリッヒ', 'Port Vale': 'ポート・ヴェイル', 'Mansfield Town': 'マンスフィールド',
         'Fleetwood Town': 'フリートウッド', 'Carlisle United': 'カーライル', 'Spartak Moscow': 'スパルタク・モスクワ'}
MON = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}


def get(url, js=True):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (arsenal-archive results)', 'Accept': 'application/json' if js else 'text/plain'})
    with urllib.request.urlopen(req, timeout=40) as r:
        b = r.read()
    return json.loads(b) if js else b.decode('utf-8', 'replace')


# ---------- ESPN ----------
def rnd(c, name, leg):
    """ESPN のラウンド名 → 記号。"""
    if c in ('PL', 'CS'): return ''
    s = (name or '').lower()
    num = {'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, '2nd': 2, '3rd': 3, '4th': 4, '5th': 5, '6th': 6}
    if 'qualifying' in s: r = 'Q3'
    elif 'play' in s: r = 'PO'
    elif 'semi' in s: r = 'SF'
    elif 'quarter' in s: r = 'QF'
    elif 'final' in s: r = 'F'
    elif 'round of' in s: r = 'R' + re.search(r'\d+', s).group(0)
    elif 'second phase' in s: r = 'GS2'
    elif 'group' in s: r = 'GS'
    elif 'league phase' in s: r = 'LP'
    else:
        m = re.search(r'round (\d)', s) or re.search(r'(second|third|fourth|fifth|sixth|\d(?:nd|rd|th)) round', s)
        if not m: return ''
        n = int(m.group(1)) if m.group(1).isdigit() else num[m.group(1)]
        r = 'QF' if (c == 'FAC' and n == 6) or (c == 'LC' and n == 5) else 'R%d' % n
    lg = re.search(r'\d', leg or '')
    return r + ('-' + lg.group(0) if lg else '')


def neutral(c, r):
    return c == 'CS' or r == 'F' or (c == 'FAC' and r == 'SF')


def espn(y):
    """ESPN のそのシーズンの終わった試合。同じ試合が二重のときは両方返す（あとで Wikipedia と合うほうを選ぶ）。"""
    out, seen = [], set()
    for lg, c in LG.items():
        for e in get(ESPN % (lg, y)).get('events', []):
            if e['id'] in seen: continue
            seen.add(e['id'])
            cp = e['competitions'][0]; st = cp['status']['type']
            if not st.get('completed'): continue
            me = [x for x in cp['competitors'] if x['team']['id'] == '359']; op = [x for x in cp['competitors'] if x['team']['id'] != '359']
            if len(me) != 1 or len(op) != 1: continue
            me, op = me[0], op[0]
            sc = lambda x: x.get('score') if isinstance(x.get('score'), dict) else {}
            if sc(me).get('value') is None or sc(op).get('value') is None: continue
            r = rnd(c, (e.get('seasonType') or {}).get('name'), (cp.get('leg') or {}).get('displayValue'))
            pf, pa = sc(me).get('shootoutScore'), sc(op).get('shootoutScore')
            ex = 'pk%d-%d' % (pf, pa) if pf is not None and pa is not None else 'aet' if st.get('name') == 'STATUS_FINAL_AET' else ''
            out.append({'d': e['date'][:10], 'c': c, 'v': 'N' if neutral(c, r) else 'H' if me['homeAway'] == 'home' else 'A', 'o': op['team']['displayName'],
                        'gf': int(float(sc(me)['value'])), 'ga': int(float(sc(op)['value'])), 'r': r, 'x': ex, 'pkq': st.get('name') == 'STATUS_FINAL_PEN'})
        time.sleep(0.2)
    out.sort(key=lambda m: (m['d'], m['c']))
    return out


# ---------- Wikipedia ----------
def templates(t):
    out = []
    for m in re.finditer(r'\{\{\s*football ?box(?: collapsible)?\s*[\|\n]', t, re.I):
        d, j = 0, m.start()
        while j < len(t):
            if t.startswith('{{', j): d += 1; j += 2
            elif t.startswith('}}', j):
                d -= 1; j += 2
                if d == 0: break
            else: j += 1
        out.append((m.start(), t[m.start():j]))
    return out


def params(tp):
    body, parts, d, cur, k = tp[2:-2], [], 0, '', 0
    while k < len(body):
        two = body[k:k + 2]
        if two in ('{{', '[['): d += 1; cur += two; k += 2
        elif two in ('}}', ']]'): d -= 1; cur += two; k += 2
        elif body[k] == '|' and d == 0: parts.append(cur); cur = ''; k += 1
        else: cur += body[k]; k += 1
    parts.append(cur)
    return {a.strip().lower(): b.strip() for a, b in (p.split('=', 1) for p in parts[1:] if '=' in p)}


def clean(s):
    s = re.sub(r'<ref[^>]*/>', '', s); s = re.sub(r'<ref.*?</ref>', '', s, flags=re.S); s = re.sub(r'<!--.*?-->', '', s, flags=re.S)
    s = re.sub(r'\{\{\s*(?:flagicon|#invoke:flag|fbaicon)[^}]*\}\}', '', s, flags=re.I)
    s = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', s)
    s = re.sub(r"'''?", '', s); s = re.sub(r'<[^>]+>', '', s)
    return s.replace('&nbsp;', ' ').strip()


def wdate(s):
    s = clean(s)
    m = re.search(r'\{\{\s*start date\s*\|(?:df=\w+\|)?(\d{4})\|(\d{1,2})\|(\d{1,2})', s, re.I)
    if m: return '%04d-%02d-%02d' % tuple(map(int, m.groups()))
    for rx, o in ((r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})', (3, 2, 1)), (r'([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})', (3, 1, 2))):
        m = re.search(rx, s)
        if m and m.group(o[1]).lower() in MON: return '%04d-%02d-%02d' % (int(m.group(o[0])), MON[m.group(o[1]).lower()], int(m.group(o[2])))
    return ''


def wiki(y):
    """Wikipedia のシーズンページの公式戦（親善試合を除く）。"""
    title = '%d–%02d_Arsenal_F.C._season' % (y, (y + 1) % 100)
    t = get(WIKI + urllib.parse.quote(title), js=False)
    heads = [(m.start(), len(m.group(1)), m.group(2).strip()) for m in re.finditer(r'^(={2,})\s*(.*?)\s*=+\s*$', t, re.M)]
    out = []
    for pos, tp in templates(t):
        P = params(tp)
        hs = [h[2].lower() for h in heads if h[0] < pos and h[1] <= 3]
        c = ''
        for h in reversed(hs[-6:]):                    # いちばん近い見出しから大会を決める
            if re.search(r'pre-season|friendl', h): c = 'X'; break
            hit = [v for k, v in SEC if k in h]
            if hit: c = hit[0]; break
            if h in ('competitions',): break
        if c in ('', 'X'): continue
        sc = re.search(r'(\d+)\s*[–\-−]\s*(\d+)', clean(P.get('score', '')))
        d = wdate(P.get('date', ''))
        if not sc or not d: continue
        d = WIKI_FIX.get((y, d), d)
        t1, t2 = clean(P.get('team1', '')), clean(P.get('team2', ''))
        home = re.search(r'\bArsenal\b', t1) is not None
        a, b = int(sc.group(1)), int(sc.group(2))
        pk = re.search(r'(\d+)\s*[–\-−]\s*(\d+)', clean(P.get('penaltyscore', '')))
        pkt = None
        if pk: pkt = (int(pk.group(1)), int(pk.group(2))) if home else (int(pk.group(2)), int(pk.group(1)))
        out.append({'d': d, 'c': c, 'home': home, 'o': re.sub(r'\b[A-Z]{3}\b', '', t2 if home else t1).strip(), 'gf': a if home else b, 'ga': b if home else a,
                    'pk': pkt, 'aet': bool(clean(P.get('aet', ''))), 'rd': clean(P.get('round', ''))})
    return out


def near(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= 1


def checked(y, E, W):
    """ESPN の試合を Wikipedia と1試合ずつ突き合わせる。(試合, 合わなかった点) を返す。"""
    bad, used, res = [], set(), []
    key = lambda m: (m['d'], m['c'], m['o'])
    groups = {}
    for m in E: groups.setdefault(key(m), []).append(m)
    for k in sorted(groups):
        L = groups[k]
        cand = [i for i, w in enumerate(W) if i not in used and w['c'] == k[1] and near(w['d'], k[0])]
        if not cand: bad.append('Wikipedia に無い: %s %s %s' % k); continue
        w = W[cand[0]]; used.add(cand[0])
        ok = [m for m in L if (m['gf'], m['ga']) == (w['gf'], w['ga'])]
        if not ok: bad.append('スコアが違う: %s %s %s ESPN %s / Wikipedia %d-%d' % (k + (','.join('%d-%d' % (m['gf'], m['ga']) for m in L), w['gf'], w['ga']))); continue
        m = ok[0]
        if m['v'] != 'N' and (m['v'] == 'H') != w['home']: bad.append('ホーム/アウェイが違う: %s %s %s' % k); continue
        epk = re.match(r'pk(\d+)-(\d+)', m['x'])
        if epk and w['pk'] and (int(epk.group(1)), int(epk.group(2))) != w['pk']: bad.append('PKが違う: %s %s %s' % k); continue
        # ESPN に PK の記録が無い古い試合（03/04 コミュニティシールドなど）は、同点（2試合制の第2戦は除く）のときだけ Wikipedia の PK を使う
        if ((m['pkq'] or epk) and not w['pk']) or (w['pk'] and m['gf'] != m['ga'] and not m['r'].endswith('-2')): bad.append('PK戦の有無が違う: %s %s %s' % k); continue
        if m['d'] != w['d']: print('  日付が1日違う（ESPN / Wikipedia）:', m['d'], w['d'], m['c'], m['o'])
        if w['pk']: m['x'] = 'pk%d-%d' % w['pk']
        elif w['aet']: m['x'] = 'aet'
        res.append(m)
    for i, w in enumerate(W):
        if i not in used: bad.append('ESPN に無い: %s %s %s %d-%d' % (w['d'], w['c'], w['o'], w['gf'], w['ga']))
    res.sort(key=lambda m: (m['d'], m['c']))
    return res, bad


def from_wiki(W):
    """00/01：Wikipedia だけから作る。CL は 1次リーグ6・2次リーグ6・準々決勝2 の順。"""
    W = sorted(W, key=lambda w: w['d']); out = []; n = 0
    words = {'second': 'R2', 'third': 'R3', 'fourth': 'R4', 'fifth': 'R5', 'quarter': 'QF', 'semi': 'SF', 'final': 'F'}
    for w in W:
        c, r = w['c'], ''
        if c == 'CL':
            n += 1; r = 'GS' if n <= 6 else 'GS2' if n <= 12 else 'QF-%d' % (n - 12)
        elif c in ('FAC', 'LC'):
            s = w['rd'].lower(); r = next((v for k, v in words.items() if k in s), '')
            if c == 'LC' and r == 'R5': r = 'QF'
        v = 'N' if neutral(c, r) else 'H' if w['home'] else 'A'
        out.append({'d': w['d'], 'c': c, 'v': v, 'o': WIKI_NAME.get(w['o'], w['o']), 'gf': w['gf'], 'ga': w['ga'], 'r': r,
                    'x': 'pk%d-%d' % w['pk'] if w['pk'] else 'aet' if w['aet'] else ''})
    return out


def rows(L):
    return [[m['d'], m['c'], m['v'], m['o'], m['gf'], m['ga'], m['r'], m['x']] for m in L]


def main():
    dry, full = '--dry' in sys.argv, '--all' in sys.argv
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    os_ = old.get('seasons') or {}
    new, fails = {}, []
    for y in range(FIRST, CURRENT + 1):
        k = str(y)
        if y != CURRENT and not full and os_.get(k):
            new[k] = os_[k]; continue
        try:
            if y in WIKI_ONLY:
                L = from_wiki(wiki(y)); bad = [] if len([m for m in L if m['c'] == 'PL']) == 38 else ['リーグ戦が38試合ない']
            elif y == CURRENT:
                L, bad = espn(y), []
                for m in L:                              # 同じ試合が二重に入っていないか（今季は突き合わせる相手がないので、あれば入れない）
                    if sum(1 for z in L if (z['d'], z['c'], z['o']) == (m['d'], m['c'], m['o'])) > 1: bad.append('二重: %s %s %s' % (m['d'], m['c'], m['o']))
            else:
                L, bad = checked(y, espn(y), wiki(y))
                if len([m for m in L if m['c'] == 'PL']) != 38: bad.append('リーグ戦が38試合ない')
        except Exception as e:
            L, bad = None, [str(e)]
        if bad or not L:
            fails.append('%s: %s' % (k, ' / '.join(bad[:6]) or '0試合'))
            if os_.get(k): new[k] = os_[k]
        else:
            new[k] = rows(L)
        time.sleep(0.3)
    n = sum(len(v) for v in new.values())
    print('シーズン %d / 試合 %d / 取れなかった・合わなかったシーズン %d' % (len(new), n, len(fails)))
    for f in fails: print('  ', f)
    if not new: raise SystemExit('1つも取れませんでした（results.json は変えません）')
    names = {}
    try: pn = json.load(open(os.path.join(ROOT, 'tools', 'past_names.json'), encoding='utf-8'))
    except Exception: pn = {}
    opps = sorted({r[3] for v in new.values() for r in v})
    for o in opps:
        if o in pn: names[o] = pn[o]
        elif o in NAMES: names[o] = NAMES[o]
    miss = [o for o in opps if o not in names]
    if miss: print('日本語表記が未登録:', ', '.join(miss))
    if (new != os_ or names != old.get('names')) and not dry:
        out = {'note': 'tools/season_results.py が自動で作るファイル。手で編集しない', 'names': names, 'seasons': new,
               'asof': datetime.now(timezone(timedelta(hours=9))).strftime('%Y-%m-%dT%H:%M:%S+09:00')}
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':')); f.write('\n')
        print('results.json を更新しました')
    if fails and (full or str(CURRENT) in ' '.join(f.split(':')[0] for f in fails)): raise SystemExit('取れなかった・合わなかったシーズンがあります')


if __name__ == '__main__':
    main()
