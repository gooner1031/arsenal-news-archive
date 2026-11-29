#!/usr/bin/env python3
"""試合後の更新：キックオフ120分後に ESPN で試合終了を確認し、スコア・スタッツ・スタメン／交代（＝採点の対象）を入れる。

  python3 tools/postmatch.py              # 次の更新が出番なら実行。出番まで待つ必要が短ければ待つ（Actions 用）
  python3 tools/postmatch.py --now        # 待たずに、いまの ESPN の状態で入れる（終了していなければ何もしない）
  python3 tools/postmatch.py --day 2026-11-29 --now --dry   # 試合を指定して試す（書き込みなし）

更新は3回（postmatch.json の `stage`）：
  1回目  キックオフの120分後。ESPN が試合終了なら入れる。延長・中断などで終わっていなければ数分おきに再確認（最大キックオフ+300分）。
  2回目  1回目の60分後。遅れて入ったスタッツ・アシスト・カードを取り直す。
  3回目  1回目の翌日 7:25（JST）以降。もう一度取り直す（毎朝7:20の更新と重なってもよい。手で直した項目は消さない）。
入れるもの：matchstats.json（スコア・フォーメーション・スタメン・交代・ベンチ・得点・スタッツ・カード）、season.json（結果の一覧）。
手で入れた項目（potm・abs・得点の補足 nt・直したアシスト）は上書きしない。xG は ESPN にないので、すでにあれば残す。
選手の「採点」はサイト側（Cloudflare Worker）で、試合終了＝キックオフ115分後から受け付ける。ここで matchstats.json に
スタメン・交代が入ることで、採点の対象選手が「出場選手」に確定する（それまでは lineup.json のスタメン＋ベンチ）。
"""
import argparse, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lineup import ESPN, JST, LEAGUE, ROOT, arrange, find_event, get, load, match_name, name_index, notify as _unused  # noqa: E402,F401
import lineup

FIRST = 120        # 1回目：キックオフの何分後か
GIVEUP = 300       # 1回目：キックオフの何分後まで終了を待つか
RECHECK = 180      # 終了待ちの確認間隔（秒）
GAP2 = 60          # 2回目：1回目の何分後か
MORNING = (7, 25)  # 3回目：翌朝（JST）
MAXWAIT = 100      # 次の出番まで何分以内なら待つか（Actions の1回の実行で待つ上限）
TEAM = 'Arsenal'
FIN = ('FULL_TIME', 'FINAL')          # ESPN の status.type.name に含まれる
KIND = [('Header', 'ヘディング'), ('Free Kick', 'FK'), ('Volley', 'ボレー'), ('Penalty', 'PK')]


def save(name, obj, indent=None, compact=False):
    with open(os.path.join(ROOT, name), 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent, separators=(',', ':') if compact else None)
        if indent: f.write('\n')


def minute(clock):
    import re
    m = re.match(r"\s*(\d+)", clock or '')
    return int(m.group(1)) if m else 0


def find_match(now, day=None):
    """対象の試合：next.json のうち、キックオフ+FIRST分を過ぎた最新の試合（3日以内）。--day で指定。"""
    ms = [m for m in (load('next.json', {}) or {}).get('matches', []) if m.get('ko')]
    # 過去の試合は next.json から消えるので、season.json の upcoming・lineup.json でも探す
    cands = list(ms)
    L = load('lineup.json', {}) or {}
    if L.get('ko') and not any(m['d'] == L['d'] for m in cands):
        cands.append({k: L.get(k) for k in ('d', 'o', 'o_en', 'c', 'ha', 'ko')})
    if day:
        return next((m for m in cands if m['d'] == day), None)
    best = None
    for m in cands:
        ko = datetime.fromisoformat(m['ko'])
        if ko + timedelta(minutes=FIRST) - timedelta(minutes=MAXWAIT) <= now and now <= ko + timedelta(days=3):
            if best is None or ko > datetime.fromisoformat(best['ko']): best = m
    return best


def event_id(m, league):
    L = load('lineup.json', {}) or {}
    if L.get('d') == m['d'] and L.get('o') == m['o'] and L.get('u', '').split('gameId/')[-1].isdigit():
        return L['u'].split('gameId/')[-1]
    ko = datetime.fromisoformat(m['ko']).astimezone(timezone.utc)
    return find_event(league, [m['d'], ko.strftime('%Y-%m-%d'), (ko - timedelta(days=1)).strftime('%Y-%m-%d')])


def read(league, eid, m):
    """ESPN の summary から試合の記録を作る。終了していなければ None"""
    s = get(ESPN % (league, 'summary?event=' + str(eid)))
    comp = s['header']['competitions'][0]
    st = comp['status']['type']
    done = bool(st.get('completed')) and any(k in st.get('name', '') for k in FIN)
    if not done: return None, st.get('detail') or st.get('name')
    ars, others = name_index()
    nm = lambda x: match_name(x, ars, others)
    me = next(c for c in comp['competitors'] if c['team']['displayName'] == TEAM)
    op = next(c for c in comp['competitors'] if c is not me)
    sc = '%s-%s' % (me['score'], op['score'])
    R = next(r for r in s['rosters'] if r['team']['displayName'] == TEAM)
    starters = [p for p in R['roster'] if p.get('starter')]
    xi, fm = arrange([(nm(p['athlete']['displayName']), (p.get('position') or {}).get('abbreviation'), int(p.get('formationPlace') or 0)) for p in starters], R.get('formation'))
    mine = {nm(p['athlete']['displayName']) for p in R['roster']}
    subs, goals = [], []
    for k in s.get('keyEvents', []):
        t, team = k['type']['text'], (k.get('team') or {}).get('displayName')
        ps = [nm(p['athlete']['displayName']) for p in k.get('participants', [])]
        mn = minute((k.get('clock') or {}).get('displayValue'))
        if t == 'Substitution' and team == TEAM and len(ps) == 2:
            subs.append({'m': mn, 'on': ps[0], 'off': ps[1]})
        elif ('Goal' in t or 'Penalty - Scored' in t) and ps:
            own = 'Own' in t
            side = team == TEAM
            if own: side = ps[0] not in mine   # オウンゴールは得をした側に数える。決めた選手が自軍にいれば相手の得点
            nt = 'オウンゴール' if own else next((v for kk, v in KIND if kk in t), '')
            goals.append({'m': mn, 't': 'A' if side else 'O', 'p': ps[0], 'a': '' if own else (ps[1] if len(ps) > 1 else ''), 'nt': nt})
    cards = [{'m': minute((k.get('clock') or {}).get('displayValue')), 'p': nm(k['participants'][0]['athlete']['displayName']), 'k': 'R' if 'Red' in k['type']['text'] else 'Y'}
             for k in s.get('keyEvents', []) if (k.get('team') or {}).get('displayName') == TEAM and 'Card' in k['type']['text'] and k.get('participants')]
    box = {t['team']['displayName']: {x['name']: x['displayValue'] for x in t['statistics']} for t in s['boxscore']['teams']}
    a, o = box.get(TEAM, {}), box.get(op['team']['displayName'], {})
    st_rows = []
    def row(label, key, unit='', conv=int):
        try: st_rows.append([label, conv(float(a[key])), conv(float(o[key])), unit])
        except Exception: pass
    row('ボール保持率', 'possessionPct', '%', lambda v: int(round(v)))
    row('シュート', 'totalShots'); row('枠内シュート', 'shotsOnTarget'); row('コーナー', 'wonCorners'); row('イエローカード', 'yellowCards')
    et = any(k in st.get('name', '') for k in ('AET', 'PEN'))
    rec = {'et': et, 'o': m['o'], 'c': m['c'], 'ha': m['ha'], 'sc': sc, 'nt': '', 'src': ['espn.com'], 'fm': fm, 'xi': xi, 'subs': subs, 'goals': goals,
           'st': st_rows, 'potm': '', 'bench': [nm(p['athlete']['displayName']) for p in R['roster'] if not p.get('starter')]}
    if st.get('name', '').endswith('PEN') or me.get('shootoutScore') is not None:
        rec['nt'] = 'PK戦 %s-%s' % (me.get('shootoutScore'), op.get('shootoutScore'))
    return rec, cards


def merge(old, new, cards):
    """ESPN の記録を、すでにある記録に重ねる。手で入れた項目は残す"""
    if not old:
        new['cards'] = cards
        return new
    out = dict(old)
    for k in ('o', 'c', 'ha', 'sc', 'fm', 'xi', 'subs', 'bench'): out[k] = new[k]
    # 得点：同じ分（±1）・同じ選手の得点は、すでにある内容（手で直したアシスト・補足）を優先
    goals = []
    for g in new['goals']:
        e = next((x for x in old.get('goals', []) if x.get('p') == g['p'] and abs(x.get('m', 0) - g['m']) <= 1), None)
        goals.append(dict(e, m=g['m']) if e else g)
    out['goals'] = goals
    # スタッツ：ESPN にない項目（xG など）は残す
    rows = {r[0]: r for r in old.get('st', [])}
    for r in new['st']: rows[r[0]] = r
    order = ['ボール保持率', 'シュート', '枠内シュート', 'xG', 'コーナー', 'イエローカード']
    out['st'] = sorted(rows.values(), key=lambda r: order.index(r[0]) if r[0] in order else 99)
    src = list(old.get('src') or [])
    out['src'] = src if 'espn.com' in src else src + ['espn.com']
    out['cards'] = cards if ('cards' not in old or old['cards'] != cards) else old['cards']
    return out


def add_result(m, rec):
    s = load('season.json', {})
    me, op = (int(x) for x in rec['sc'].split('-'))
    r = 'W' if me > op else 'L' if me < op else 'D'
    # jst＝キックオフ、ft＝試合終了（日本時間）。サイトはこの ft から24時間、ホームを「直近の試合」にする（index.html の tdEnd）
    ko = datetime.fromisoformat(m['ko']).astimezone(JST)
    ft = ko + timedelta(minutes=150 if rec.get('et') else 115)
    row = {'d': m['d'], 'c': m['c'], 'ha': m['ha'], 'o': m['o'], 'sc': rec['sc'], 'r': r, 'nt': rec.get('nt', ''),
           'jst': ko.strftime('%Y-%m-%dT%H:%M'), 'ft': ft.strftime('%Y-%m-%dT%H:%M')}
    res = s.setdefault('results', [])
    i = next((i for i, x in enumerate(res) if x.get('d') == m['d'] and x.get('o') == m['o']), None)
    if i is None: res.append(row)
    else: res[i] = dict(row, **{k: v for k, v in res[i].items() if k in ('nt',) and v})
    s['upcoming'] = [x for x in s.get('upcoming', []) if not (x.get('d') == m['d'] and x.get('o') == m['o'])]
    return s


def due(m, state, now):
    """次の更新（stage 1〜3）の出番の時刻。3回とも終わっていれば None"""
    ko = datetime.fromisoformat(m['ko'])
    stage = state.get('stage', 0)
    if stage == 0: return 1, ko + timedelta(minutes=FIRST)
    at = datetime.fromisoformat(state['at'])
    if stage == 1: return 2, at + timedelta(minutes=GAP2)
    if stage == 2:
        nxt = (at.astimezone(JST) + timedelta(days=1)).replace(hour=MORNING[0], minute=MORNING[1], second=0, microsecond=0)
        if at.astimezone(JST).hour < 7 or (at.astimezone(JST).hour == 7 and at.astimezone(JST).minute < MORNING[1]):
            nxt = at.astimezone(JST).replace(hour=MORNING[0], minute=MORNING[1], second=0, microsecond=0)
        return 3, nxt
    return None, None


# ---- ハイライト動画：スタッツを入れた（1回目の更新）あと、1時間ごとに最長24時間、Arsenal公式の動画を探す ----
HL_EVERY = 60      # 確認の間隔（分）
HL_UNTIL = 24      # 1回目の更新から何時間まで
HL_WAIT = 20       # 次の確認までこの分数以内なら、起動した実行の中で待つ


def hl_found(m, rec_sc, new_ids=None):
    """highlights.json に、この試合と確かめられた Arsenal公式の動画があるか。照合は index.html の hlOk と同じ考え方：
    タイトルのスコア（ホームが先）が結果と一致し、相手が合い、投稿日があれば試合日の前日〜5日後。"""
    ko = datetime.fromisoformat(m['ko']).astimezone(timezone.utc)
    ha = m.get('ha', 'H')
    me, op = rec_sc.split('-')
    want = (me, op) if ha != 'A' else (op, me)
    words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", m.get('o_en', ''))]
    for x in load('highlights.json', []) or []:
        if x.get('src') != 'arsenal': continue
        t = x.get('t', '')
        mm = re.search(r'([A-Za-z .&\'-]+?)\s+vs\.?\s+([A-Za-z .&\'-]+?)\s*\((\d+)\s*[-–]\s*(\d+)', t)
        if not mm: continue
        h, a, hs, as_ = mm.group(1).strip(), mm.group(2).strip(), mm.group(3), mm.group(4)
        if (hs, as_) != want: continue
        mine_home = h.lower().startswith('arsenal')
        if mine_home != (ha != 'A'): continue
        opp = (a if mine_home else h).lower()
        if words and not any(w in opp for w in words): continue
        if not x.get('p') and new_ids is not None and x['id'] not in new_ids: continue   # 投稿日のない動画は、今回の取得で初めて見つかったものだけ（過去の試合の動画を取り違えない）
        if x.get('p'):
            dt = (datetime.fromisoformat(x['p']).replace(tzinfo=timezone.utc) - ko).total_seconds() / 86400
            if dt < -1.5 or dt > 5: continue
        return x
    return None


def highlights(a):
    """戻り値：highlights.json を更新したら True。postmatch.json の hl に回数・最終確認・見つかった動画を記録"""
    now = datetime.now(timezone.utc)
    P = load('postmatch.json', {}) or {}
    for d, st in sorted(P.items(), reverse=True):
        if st.get('stage', 0) < 1 or 'at' not in st: continue
        at = datetime.fromisoformat(st['at'])
        if now > at + timedelta(hours=HL_UNTIL): continue
        hl = st.setdefault('hl', {})
        if hl.get('found'): continue
        due = datetime.fromisoformat(hl['last']) + timedelta(minutes=HL_EVERY) if hl.get('last') else at + timedelta(minutes=HL_EVERY)
        if not a.now:
            wait = (due - now).total_seconds()
            if wait > HL_WAIT * 60:
                print('ハイライト：次は %s JST' % due.astimezone(JST).strftime('%m/%d %H:%M')); continue
            if wait > 0:
                print('ハイライト：%d 分待つ' % (wait // 60)); sys.stdout.flush(); time.sleep(wait)
        m = next((x for x in (load('next.json', {}) or {}).get('matches', []) if x['d'] == d), None) or {}
        S = (load('matchstats.json', {}) or {}).get(d, {})
        m = dict(m, d=d, ko=m.get('ko') or (load('lineup.json', {}) or {}).get('ko') or '', ha=S.get('ha') or m.get('ha', 'H'),
                 o_en=m.get('o_en') or (load('lineup.json', {}) or {}).get('o_en', ''))
        if not m['ko'] or not S.get('sc'): continue
        before = open(os.path.join(ROOT, 'highlights.json'), encoding='utf-8').read() if os.path.exists(os.path.join(ROOT, 'highlights.json')) else ''
        ids0 = {x['id'] for x in (json.loads(before) if before else [])}
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'fetch_highlights.py')], cwd=ROOT, capture_output=True, text=True)
        print(r.stdout[-400:]); 
        if r.returncode: print('fetch_highlights 失敗', r.stderr[-300:])
        hl['n'] = hl.get('n', 0) + 1; hl['last'] = now.isoformat(timespec='seconds')
        ids1 = {x['id'] for x in (load('highlights.json', []) or [])}
        f = hl_found(m, S['sc'], ids1 - ids0)
        if f: hl['found'] = f['id']; print('ハイライト見つかった：', f['t'][:80], f['u'])
        else: print('ハイライト：まだ見つからない（%d回目）' % hl['n'])
        if not a.dry:
            save('postmatch.json', P, indent=1)
        after = open(os.path.join(ROOT, 'highlights.json'), encoding='utf-8').read()
        if a.dry:
            open(os.path.join(ROOT, 'highlights.json'), 'w', encoding='utf-8').write(before); return False
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--now', action='store_true', help='出番を待たずに、いまの ESPN の状態で入れる')
    ap.add_argument('--day'); ap.add_argument('--dry', action='store_true')
    ap.add_argument('--hl', action='store_true', help='ハイライト動画の確認だけ行う（スタッツ・順位表は触らない）')
    a = ap.parse_args()
    if a.hl:
        up = highlights(a)
        if up and os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write('hl=1\n')
        return 0
    now = datetime.now(timezone.utc)
    m = find_match(now, a.day)
    if not m:
        print('対象の試合なし'); return 0
    league = LEAGUE.get(m['c'])
    if not league:
        print('ESPN の大会が不明：', m['c']); return 0
    P = load('postmatch.json', {}) or {}
    state = P.get(m['d'], {})
    ko = datetime.fromisoformat(m['ko'])
    stage, when = due(m, state, now)
    if stage is None:
        print('%s %s：3回の更新は完了' % (m['d'], m['o'])); return 0
    if not a.now:
        wait = (when - now).total_seconds()
        if wait > MAXWAIT * 60:
            print('次（%d回目）は %s JST。まだ待たない' % (stage, when.astimezone(JST).strftime('%m/%d %H:%M'))); return 0
        if wait > 0:
            print('%d回目まで %d 分待つ' % (stage, wait // 60)); sys.stdout.flush(); time.sleep(wait)
    eid = event_id(m, league)
    if not eid:
        print('ESPN に試合が見つからない'); return 1
    while True:
        try:
            rec, extra = read(league, eid, m)
        except Exception as ex:
            rec, extra = None, 'error %s' % ex
        if rec: break
        if a.now or stage != 1 or datetime.now(timezone.utc) > ko + timedelta(minutes=GIVEUP):
            print('試合終了を確認できない（%s）：何も入れない' % extra); return 0
        print(datetime.now(timezone.utc).strftime('%H:%M:%S'), '試合はまだ終わっていない（%s）' % extra); sys.stdout.flush()
        time.sleep(RECHECK)
    ms = load('matchstats.json', {})
    et = rec.pop('et', False)
    ms[m['d']] = merge(ms.get(m['d']), rec, extra)
    print('%d回目：%s vs %s %s ／スタメン%d人・交代%d・得点%d・カード%d' % (stage, m['d'], m['o'], rec['sc'], len(rec['xi']), len(rec['subs']), len(rec['goals']), len(extra)))
    if a.dry:
        print(json.dumps(ms[m['d']], ensure_ascii=False)); return 0
    save('matchstats.json', ms)
    save('season.json', add_result(m, dict(rec, et=et)), compact=True)
    P[m['d']] = {'stage': stage, 'at': state.get('at') if stage > 1 else datetime.now(timezone.utc).isoformat(timespec='seconds'),
                 'last': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'espn': str(eid), 'o': m['o'], 'sc': rec['sc'], **({'hl': state['hl']} if state.get('hl') else {})}
    save('postmatch.json', P, indent=1)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write('updated=1\nstage=%d\nscore=%s\n' % (stage, rec['sc']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
