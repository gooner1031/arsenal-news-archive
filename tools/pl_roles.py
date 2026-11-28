#!/usr/bin/env python3
"""プレミアリーグの選手を CF・WG・OM（IH）・DM・SB・CB・GK の7つに分ける（選手の比較で、同じ役割の選手どうしを比べるため）。

  python3 tools/pl_roles.py            # 取得して、クラブごとの分類を表示（league.json は書かない。書くのは tools/league.py）
  python3 tools/pl_roles.py アーセナル   # そのクラブだけ表示

何を根拠にしているか（人が決めた表ではなく、試合ごとの記録から数える）:
- ESPN の公開データ（キー不要・非公式）の試合ごとの先発メンバー。各クラブのフォーメーション（例 4-2-3-1）と、11人それぞれの配置
  （formationPlace＝フォーメーション内の何番の位置か）が付いている。これを下の PLACE の表で7つの役割に直す。
- 選手ごとに「どの役割で何分先発したか」を今季の全試合ぶん足して、いちばん長い役割をその選手の役割にする。
- 途中出場は配置が付かないので、「交代で下がった選手の役割をそのまま引き継いだ」とみなす（推定）。先発が1試合も無い選手だけ、これで決める
  （プレミアリーグ公式（FPL）の DF／MF／FW に合う役割を優先）。
- ESPN に出場記録が無い選手（名前が合わなかった場合も含む）は、プレミアリーグ公式（FPL）の GK／DF／MF／FW から GK／CB／DM／CF とする（推定）。

限界（サイトの注記にも書く）:
- フォーメーションは ESPN の表記どおり。4-3-3 のインサイドハーフが 4-2-3-1 の2ボランチの片方として記録されることがある（その場合は DM に数える）。
- 3バックのウイングバックは SB、3-4-2-1 の2シャドーは OM に入れている。
- 試合中の配置変更は反映されない（先発時の配置だけ）。

取得済みの試合は tools/pl_roles.json に保存して取り直さない（1試合ずつしか取れないため）。サイトはこのファイルを読まない。
"""
import json, os, re, sys, unicodedata, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, 'tools', 'pl_roles.json')
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/'
ROLES = ['GK', 'CB', 'SB', 'DM', 'OM', 'WG', 'CF']
FPL_ROLE = {1: 'GK', 2: 'CB', 3: 'DM', 4: 'CF'}          # ESPN に出場記録が無いときの代わり（推定）
FPL_FIT = {2: ('CB', 'SB'), 3: ('DM', 'OM', 'WG'), 4: ('CF', 'WG')}   # 途中出場だけの選手は、FPL の位置に合う役割を優先する（交代で配置が変わることがあるため）

# フォーメーションごとの「配置の番号 → 役割」。番号は ESPN の formationPlace（1 は常に GK）。
# 今季のプレミアで実際に出た並びと、よくある並びを入れてある。ここに無いフォーメーションは by_abbr（略号から決める）に回り、実行時に名前を表示する
PLACE = {
    '4-2-3-1': {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 8: 'DM', 7: 'WG', 11: 'WG', 10: 'OM', 9: 'CF'},
    '4-3-3':   {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 7: 'OM', 8: 'OM', 10: 'WG', 11: 'WG', 9: 'CF'},
    '4-1-4-1': {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 7: 'WG', 11: 'WG', 8: 'OM', 10: 'OM', 9: 'CF'},
    '4-4-2':   {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 8: 'DM', 7: 'WG', 11: 'WG', 9: 'CF', 10: 'CF'},
    '4-4-1-1': {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 8: 'DM', 7: 'WG', 11: 'WG', 10: 'OM', 9: 'CF'},
    '4-3-2-1': {2: 'SB', 3: 'SB', 5: 'CB', 6: 'CB', 4: 'DM', 7: 'OM', 8: 'OM', 10: 'OM', 11: 'OM', 9: 'CF'},
    '3-4-2-1': {4: 'CB', 5: 'CB', 6: 'CB', 2: 'SB', 3: 'SB', 7: 'DM', 8: 'DM', 10: 'OM', 11: 'OM', 9: 'CF'},
    '3-4-3':   {4: 'CB', 5: 'CB', 6: 'CB', 2: 'SB', 3: 'SB', 7: 'DM', 8: 'DM', 10: 'WG', 11: 'WG', 9: 'CF'},
    '3-5-2':   {4: 'CB', 5: 'CB', 6: 'CB', 2: 'SB', 3: 'SB', 7: 'DM', 8: 'DM', 11: 'OM', 9: 'CF', 10: 'CF'},
    '3-1-4-2': {4: 'CB', 5: 'CB', 6: 'CB', 8: 'DM', 2: 'SB', 3: 'SB', 7: 'OM', 11: 'OM', 9: 'CF', 10: 'CF'},
    '5-4-1':   {2: 'SB', 3: 'SB', 4: 'CB', 5: 'CB', 6: 'CB', 7: 'WG', 11: 'WG', 8: 'DM', 10: 'DM', 9: 'CF'},
    '5-3-2':   {2: 'SB', 3: 'SB', 4: 'CB', 5: 'CB', 6: 'CB', 8: 'DM', 7: 'OM', 11: 'OM', 9: 'CF', 10: 'CF'},
}
# ESPN のクラブ名 → FPL の short_name（選手を同じクラブの中で名前合わせするため）
ESPN_SHORT = {'Arsenal': 'ARS', 'Aston Villa': 'AVL', 'AFC Bournemouth': 'BOU', 'Brentford': 'BRE', 'Brighton & Hove Albion': 'BHA', 'Chelsea': 'CHE',
              'Coventry City': 'COV', 'Crystal Palace': 'CRY', 'Everton': 'EVE', 'Fulham': 'FUL', 'Hull City': 'HUL', 'Ipswich Town': 'IPS',
              'Leeds United': 'LEE', 'Liverpool': 'LIV', 'Manchester City': 'MCI', 'Manchester United': 'MUN', 'Newcastle United': 'NEW',
              'Nottingham Forest': 'NFO', 'Tottenham Hotspur': 'TOT', 'Sunderland': 'SUN', 'West Ham United': 'WHU', 'Wolverhampton Wanderers': 'WOL',
              'Burnley': 'BUR', 'Leicester City': 'LEI', 'Southampton': 'SOU', 'Sheffield United': 'SHU', 'West Bromwich Albion': 'WBA',
              'Middlesbrough': 'MID', 'Norwich City': 'NOR', 'Watford': 'WAT', 'Luton Town': 'LUT'}


def get(path):
    req = urllib.request.Request(ESPN + path, headers={'User-Agent': 'Mozilla/5.0 (arsenal-archive league)', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def by_abbr(ab, back3):
    """表に無いフォーメーション用：ESPN の配置の略号だけから決める（中央のMFは DM に寄せる）。"""
    ab = (ab or '').upper()
    if ab.startswith('G'): return 'GK'
    if ab in ('RB', 'LB', 'RWB', 'LWB'): return 'SB'
    if ab.startswith('CD') or ab in ('CB', 'SW'): return 'CB'
    if ab in ('RM', 'LM'): return 'SB' if back3 else 'WG'
    if ab in ('AM-R', 'AM-L', 'RF', 'LF', 'RW', 'LW'): return 'WG'
    if ab == 'AM': return 'OM'
    if ab in ('F', 'ST', 'SS') or ab.startswith('CF'): return 'CF'
    return 'DM'


def minute(play):
    m = re.match(r'(\d+)', ((play.get('clock') or {}).get('displayValue') or ''))
    return min(int(m.group(1)), 90) if m else None


def read_event(s):
    """summary → [[ESPNのクラブ名, フォーメーション, [[選手id, 名前, 役割, 分, 先発なら1], ...]], ...]。先発が11人そろっていないクラブがあれば None。"""
    out = []
    for r in s.get('rosters', []):
        R = r.get('roster') or []
        if sum(1 for p in R if p.get('starter')) != 11:
            return None
        fm = r.get('formation') or ''
        table, back3 = PLACE.get(fm), fm.startswith('3')
        role, rows = {}, []
        for p in R:
            if p.get('starter'):
                fp = int(p.get('formationPlace') or 0)
                role[p['athlete']['id']] = 'GK' if fp == 1 else (table or {}).get(fp) or by_abbr((p.get('position') or {}).get('abbreviation'), back3)
        subs = [p for p in R if not p.get('starter') and p.get('subbedIn')]
        for _ in range(3):                                   # 交代で入った選手は、下がった選手の役割を引き継ぐ（交代で入った選手がさらに交代することがある）
            for p in subs:
                for_id = ((p.get('subbedInFor') or {}).get('athlete') or {}).get('id')
                if p['athlete']['id'] not in role and for_id in role:
                    role[p['athlete']['id']] = role[for_id]
        for p in R:
            pid = p['athlete']['id']
            if pid not in role:
                continue
            sub = [m for m in (minute(x) for x in p.get('plays') or [] if x.get('substitution')) if m is not None]
            if p.get('starter'):
                mins = sub[0] if p.get('subbedOut') and sub else 90
            else:
                mins = (sub[1] if p.get('subbedOut') and len(sub) > 1 else 90) - (sub[0] if sub else 90)
            rows.append([pid, p['athlete'].get('displayName') or '', role[pid], max(mins, 1), 1 if p.get('starter') else 0])
        out.append([(r.get('team') or {}).get('displayName') or '', fm, rows])
    return out if len(out) == 2 else None


def collect(fixtures, everything=False, write=True):
    """FPL の fixtures（終わった試合の日付）をもとに、ESPN から試合ごとの先発配置を集める。{試合id: read_event の結果}。取れなかった試合は入らない（次回また取る）。"""
    try:
        cache = {} if everything else json.load(open(CACHE, encoding='utf-8'))
    except Exception:
        cache = {}
    days, ev = cache.get('days') or {}, cache.get('ev') or {}
    want = {}
    for x in fixtures:
        if x.get('finished') and x.get('kickoff_time'):
            k = x['kickoff_time'][:10].replace('-', '')
            want[k] = want.get(k, 0) + 1
    for k in sorted(want):
        if len([i for i in days.get(k, []) if i in ev]) >= want[k]:   # その日の試合は全部取得済み
            continue
        try:
            ids = [e['id'] for e in get('scoreboard?dates=' + k).get('events', []) if e['status']['type'].get('completed')]
        except Exception as ex:
            print('ESPN の試合一覧が取れなかった日:', k, ex)
            continue
        days[k] = ids
        for i in ids:
            if i in ev:
                continue
            try:
                got = read_event(get('summary?event=' + i))
            except Exception as ex:
                print('ESPN の先発が取れなかった試合:', i, ex)
                continue
            if got:
                ev[i] = got
    new = {'note': 'tools/pl_roles.py が自動で作るファイル（ESPN の試合ごとの先発配置）。手で編集しない',
           'days': {k: days[k] for k in sorted(days)}, 'ev': {k: ev[k] for k in sorted(ev)}}
    if write and new != cache:
        with open(CACHE, 'w', encoding='utf-8') as f:
            json.dump(new, f, ensure_ascii=False, separators=(',', ':'))
            f.write('\n')
    return ev


def norm(s):
    s = (s or '').replace('ø', 'o').replace('Ø', 'O').replace('ð', 'd').replace('ł', 'l').replace('đ', 'd').replace('ß', 'ss').replace('æ', 'ae').replace('ı', 'i')
    s = ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z ]', ' ', s.replace('-', ' ')).split()


def tally(ev):
    """{(ESPNのクラブ名, 選手id): {'n': 名前, 's': {役割: [先発の試合数, 分]}, 'b': {役割: [途中出場の試合数, 分]}}}"""
    T = {}
    for i in sorted(ev):
        for club, fm, rows in ev[i]:
            for pid, name, role, mins, st in rows:
                t = T.setdefault((club, pid), {'n': name, 's': {}, 'b': {}})
                c = t['s' if st else 'b'].setdefault(role, [0, 0])
                c[0] += 1; c[1] += mins
    return T


def assign(boot, ev):
    """FPL の選手id → [役割, 根拠]。根拠は 'DM9,OM2'（先発した試合数。多い順）／'~DM3'（先発なし・途中出場で入れ替わった相手の役割）／''（ESPN に記録なし＝FPL の位置から）。
    名前合わせは同じクラブの中で行う（フルネーム → 名前の語がすべて含まれる → 姓が1人だけ）。合わなかった ESPN の選手は unmatched に入れて返す。"""
    short = {t['id']: t['short_name'] for t in boot['teams']}
    by_club = {}
    for e in boot['elements']:
        by_club.setdefault(short[e['team']], []).append(e)
    full = lambda e: norm(e['first_name'] + ' ' + e['second_name'])
    T, res, unmatched = tally(ev), {}, []

    def find(pool, toks):
        hit = [e for e in pool if full(e) == toks]
        if len(hit) != 1: hit = [e for e in pool if set(toks) <= set(full(e) + norm(e['web_name']))]
        if len(hit) != 1: hit = [e for e in pool if set(full(e)) <= set(toks)]
        if len(hit) != 1: hit = [e for e in pool if ''.join(full(e)) == ''.join(toks)]                     # 「Da Silva」と「Dasilva」
        if len(hit) != 1: hit = [e for e in pool if toks and toks[-1] in full(e) + norm(e['web_name'])]
        if len(hit) != 1: hit = [e for e in pool if toks and toks[0] in full(e)[-1:]]                         # 「Fatawu Issahaku」と「Abdul Fatawu」
        return hit[0] if len(hit) == 1 else None

    merged = {}
    for (club, pid), t in T.items():
        toks = norm(t['n'])
        e = find(by_club.get(ESPN_SHORT.get(club), []), toks) or find(boot['elements'], toks)   # 今季プレミアの中で移籍した選手は全クラブから探す
        if not e:
            unmatched.append('%s (%s)' % (t['n'], club))
            continue
        m = merged.setdefault(e['id'], {'s': {}, 'b': {}})
        for k in 'sb':
            for role, (n, mins) in t[k].items():
                c = m[k].setdefault(role, [0, 0]); c[0] += n; c[1] += mins
    for e in boot['elements']:
        m = merged.get(e['id'])
        if e['element_type'] == 1 or not m or not (m['s'] or m['b']):
            res[e['id']] = [FPL_ROLE.get(e['element_type'], 'DM'), '']
            continue
        src = m['s'] or m['b']
        if m['s']:
            order = sorted(src, key=lambda r: (-src[r][1], -src[r][0], ROLES.index(r)))  # 先発した分が長い順
        else:                                                                            # 途中出場だけ：FPL の位置に合う役割を先に、その中で試合数の多い順
            fit = FPL_FIT.get(e['element_type'], ())
            order = sorted(src, key=lambda r: (r not in fit, -src[r][0], -src[r][1], ROLES.index(r)))
        res[e['id']] = [order[0], ('' if m['s'] else '~') + ','.join('%s%d' % (r, src[r][0]) for r in order)]
    return res, sorted(unmatched)


def main():
    fpl = lambda p: json.load(urllib.request.urlopen(urllib.request.Request('https://fantasy.premierleague.com/api/' + p, headers={'User-Agent': 'Mozilla/5.0 (arsenal-archive league)'}), timeout=40))
    boot, fixtures = fpl('bootstrap-static/'), fpl('fixtures/')
    ev = collect(fixtures, '--all' in sys.argv)
    res, unmatched = assign(boot, ev)
    fms = {}
    for rows in ev.values():
        for club, fm, _ in rows:
            fms[fm] = fms.get(fm, 0) + 1
    print('%d試合。フォーメーション: %s' % (len(ev), ', '.join('%s×%d%s' % (f, n, '' if f in PLACE else '（表に無い）') for f, n in sorted(fms.items(), key=lambda x: -x[1]))))
    if unmatched:
        print('FPL の選手と名前が合わなかった ESPN の選手 %d人:\n  ' % len(unmatched) + '\n  '.join(unmatched))
    names = json.load(open(os.path.join(ROOT, 'tools', 'league_names.json'), encoding='utf-8'))
    from league import CLUBS
    only = [a for a in sys.argv[1:] if not a.startswith('--')]
    for t in sorted(boot['teams'], key=lambda t: t['id']):
        ja = CLUBS.get(t['short_name'], t['name'])
        if only and ja not in only:
            continue
        print('\n■ ' + ja)
        for role in ROLES:
            el = [e for e in boot['elements'] if e['team'] == t['id'] and e['minutes'] > 0 and res[e['id']][0] == role]
            el.sort(key=lambda e: -e['minutes'])
            print('  %-3s %s' % (role, ' / '.join('%s（%s）' % (names.get(e['web_name'] + '@' + t['short_name']) or names.get(e['web_name']) or e['web_name'], res[e['id']][1] or ('公式の登録' if role == 'GK' else 'FPLから推定')) for e in el)))


if __name__ == '__main__':
    main()
