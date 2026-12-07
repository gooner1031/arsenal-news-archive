#!/usr/bin/env python3
"""相手チームのスタメン・ベンチ・交代を matchstats.json の oxi / ofm / obench / osubs に入れる。

  python3 tools/opp_lineup.py              # oxi がまだない試合に入れる（新しい試合から）
  python3 tools/opp_lineup.py --all        # 全試合を取り直す
  python3 tools/opp_lineup.py --day 2026-12-06 --dry   # 1試合だけ、書き込まずに表示

- 取得元は ESPN の公開データ（lineup.py と同じ。キー不要・非公式）。選手名は ESPN の英語表記のまま（相手選手は meta.json にいないため）。
- oxi は GK→守備→中盤→攻撃の順・各列は右→左（アーセナル側 xi と同じ並べ方）。osubs は {m, on, off}。
- 11人そろわない・取れない試合は入れない（推測で埋めない）。次回の実行でもう一度試す。
- 試合後の更新で、cards.py のあとに実行する。
"""
import argparse, json, os, re, sys
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lineup as L

MS = os.path.join(L.ROOT, 'matchstats.json')


def read_opp(league, eid):
    s = L.get(L.ESPN % (league, 'summary?event=' + str(eid)))
    for r in s.get('rosters', []):
        if (r.get('team') or {}).get('displayName', '') == 'Arsenal': continue
        R = r.get('roster') or []
        st = [p for p in R if p.get('starter')]
        if len(st) != 11: return None
        nm = lambda p: p['athlete'].get('displayName')
        xi, fm = L.arrange([(nm(p), (p.get('position') or {}).get('abbreviation'), int(p.get('formationPlace') or 0)) for p in st], r.get('formation'))
        tid = (r.get('team') or {}).get('id')
        subs = []
        for k in s.get('keyEvents', []):
            if (k.get('type') or {}).get('type') != 'substitution' or str((k.get('team') or {}).get('id')) != str(tid): continue
            pa = [x['athlete']['displayName'] for x in k.get('participants', [])]
            m = re.match(r"\d+", (k.get('clock') or {}).get('displayValue', ''))
            if len(pa) == 2 and m: subs.append({'m': int(m.group()), 'on': pa[0], 'off': pa[1]})
        return {'oxi': xi, 'ofm': fm, 'obench': [nm(p) for p in R if not p.get('starter')], 'osubs': subs}
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--all', action='store_true'); ap.add_argument('--dry', action='store_true'); ap.add_argument('--day')
    a = ap.parse_args()
    ms = json.load(open(MS, encoding='utf-8'))
    days = [a.day] if a.day else [d for d in sorted(ms, reverse=True) if a.all or 'oxi' not in ms[d]]
    n = 0
    for d in days:
        S = ms.get(d)
        lg = S and L.LEAGUE.get(S.get('c'))
        if not lg: print(d, '大会が不明', S and S.get('c')); continue
        t = datetime.fromisoformat(d)
        eid = L.find_event(lg, [d, (t - timedelta(days=1)).strftime('%Y-%m-%d'), (t + timedelta(days=1)).strftime('%Y-%m-%d')])
        try: got = read_opp(lg, eid) if eid else None
        except Exception as ex: print(d, 'error', ex); got = None
        if not got: print(d, S.get('o'), '取れず（あとでもう一度）'); continue
        print(d, S.get('o'), got['ofm'], ' / '.join(got['oxi']))
        if not a.dry: S.update(got); n += 1
    if n and not a.dry:
        with open(MS, 'w', encoding='utf-8') as f: json.dump(ms, f, ensure_ascii=False)
    print('更新', n, '試合')
    return 0


if __name__ == '__main__':
    sys.exit(main())
