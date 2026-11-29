#!/usr/bin/env python3
"""プレミアリーグの順位表（season.json の table・tableAsof・posHist）を league.json の全試合結果から作る。

  python3 tools/table.py            # 作り直して season.json に書く（変わったときだけ）
  python3 tools/table.py --dry      # 書かずに順位表だけ表示
  python3 tools/table.py --until 2026-11-28T23:59   # その時刻（日本時間）までに始まった試合だけで数える（検算用）

- league.json（tools/league.py・FPL）の weeks にある終了済みの試合だけを数える。順位は 勝ち点 → 得失点差 → 総得点（→ クラブ名）。
- posHist は「全クラブの節ごとの順位」。その節の全試合が終わっている節（1節〜）だけ入れる。サイトは比較相手を自由に選べる。
- tableAsof は「第N節終了時点（M/D時点）」。次の節がすでに一部終わっているときは「第N節の一部終了時点」。
- season.json の他の項目には触れない。試合後の更新（.github/workflows/postmatch.yml）が league.py のあとに実行する。
"""
import argparse, json, os, sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JST = timezone(timedelta(hours=9))


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


def build(L, until=None):
    C, W = L['clubs'], L['weeks']
    weeks = sorted(int(k) for k in W)
    fin = lambda m: len(m) >= 5 and (until is None or m[0] <= until)
    def standings(ws):
        T = {c: dict(P=0, W=0, D=0, L=0, GF=0, GA=0, res=[]) for c in C}
        games = sorted((m for w in ws for m in W[str(w)] if fin(m)), key=lambda m: m[0])
        for m in games:
            for t, f, g in ((C[m[1]], m[3], m[4]), (C[m[2]], m[4], m[3])):
                r = T[t]; r['P'] += 1; r['GF'] += f; r['GA'] += g
                k = 'W' if f > g else 'L' if f < g else 'D'
                r[k] += 1; r['res'].append(k)
        for r in T.values():
            r['Pts'] = 3 * r['W'] + r['D']; r['GD'] = r['GF'] - r['GA']
        return sorted(C, key=lambda c: (-T[c]['Pts'], -T[c]['GD'], -T[c]['GF'], c)), T
    done = [w for w in weeks if all(fin(m) for m in W[str(w)])]
    full = 0
    for w in weeks:                    # 1節から続けて全試合が終わっている節の数
        if w in done: full = w
        else: break
    hist = {c: [] for c in C}
    for n in range(1, full + 1):
        order, _ = standings(range(1, n + 1))
        for i, c in enumerate(order): hist[c].append(i + 1)
    order, T = standings(weeks)
    rows = [{'p': i + 1, 't': c, 'P': T[c]['P'], 'W': T[c]['W'], 'D': T[c]['D'], 'L': T[c]['L'], 'GF': T[c]['GF'], 'GA': T[c]['GA'],
             'Pts': T[c]['Pts'], 'f': ''.join(T[c]['res'][-5:])} for i, c in enumerate(order)]
    played = [m for w in weeks for m in W[str(w)] if fin(m)]
    last = max((datetime.fromisoformat(m[0]).replace(tzinfo=JST) + timedelta(minutes=115) for m in played), default=None)
    part = any(fin(m) for m in W.get(str(full + 1), [])) if full < max(weeks) else False
    asof = '第%d節%s（%d/%d時点）' % (full + (1 if part else 0), 'の一部終了時点' if part else '終了時点', last.month, last.day) if last else ''
    return rows, asof, hist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true'); ap.add_argument('--until')
    a = ap.parse_args()
    L, S = load('league.json'), load('season.json')
    rows, asof, hist = build(L, a.until)
    for r in rows: print('%2d %-16s P%-2d %d-%d-%d GD%+d Pts%-2d %s' % (r['p'], r['t'], r['P'], r['W'], r['D'], r['L'], r['GF'] - r['GA'], r['Pts'], r['f']))
    print(asof, '／posHist', len(hist['アーセナル']), '節')
    if a.dry or a.until: return 0
    if S.get('table') == rows and S.get('tableAsof') == asof and S.get('posHist') == hist:
        print('変更なし'); return 0
    S['table'], S['tableAsof'], S['posHist'] = rows, asof, hist
    with open(os.path.join(ROOT, 'season.json'), 'w', encoding='utf-8') as f:
        json.dump(S, f, ensure_ascii=False, separators=(',', ':'))
    print('season.json の順位表を更新'); return 0


if __name__ == '__main__':
    sys.exit(main())
