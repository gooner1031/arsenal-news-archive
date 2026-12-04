#!/usr/bin/env python3
"""squads.json（シーズン別スカッド）の数字が、手元のほかのデータと食い違っていないかを確かめる。

  python3 tools/test_squads.py

1. 大会ごとの先発の合計が「11人 × 試合数」になっている（試合数は results.json）
2. 大会ごとの得点の合計が、チームの得点を超えていない（差はオウンゴール）
3. プレミアリーグの先発・途中出場・得点が、試合ごとの記録（squadm/）の合計と同じ
4. 背番号 0 や、国旗の出ない国コードがない

出典どうしで食い違って決着していないものは KNOWN に書く（画面では ck=1 の注記が出る）。
"""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load = lambda f: json.load(open(os.path.join(ROOT, f), encoding='utf-8'))
SQ, RES = load('squads.json')['seasons'], load('results.json')['seasons']
# プレミア公式の記録と合わないが、ほかの2出典（Wikipedia・Soccerbase）が一致しているもの
KNOWN = {('2002', 'Lauren'),          # 得点：公式の記録は1、Wikipedia と Soccerbase は2
         ('2011', 'Nico Yennaris')}   # 途中出場1：公式の試合ごとの記録に名前がない
bad = []
html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
flags = set(re.findall(r"([A-Z_]+):'", re.search(r"const SQF=\{(.*?)\};", html, re.S).group(1)))
for y in sorted(SQ):
    L = SQ[y]
    games = {}
    for r in RES.get(y, []):
        if r[4] is None: continue
        k = {'CL': 'EU', 'EL': 'EU'}.get(r[1], r[1])
        g = games.setdefault(k, [0, 0]); g[0] += 1; g[1] += r[4]
    for k, (n, goals) in games.items():
        starts = sum(p.get('st', {}).get(k, [0, 0, 0])[0] for p in L)
        scored = sum(p.get('st', {}).get(k, [0, 0, 0])[2] for p in L)
        if starts != 11 * n: bad.append(f'{y} {k}: 先発の合計 {starts}（{n}試合なら {11 * n}）')
        if scored > goals: bad.append(f'{y} {k}: 選手の得点の合計 {scored} がチームの得点 {goals} を超えている')
    f = os.path.join(ROOT, 'squadm', y + '.json')
    logs = json.load(open(f, encoding='utf-8'))['p'] if os.path.exists(f) else None
    for p in L:
        if p.get('no') == '0': bad.append(f"{y} {p['n']}: 背番号 0")
        if p.get('c') and p['c'] not in flags: bad.append(f"{y} {p['n']}: 国旗のない国コード {p['c']}")
        if logs is None or (y, p['n']) in KNOWN: continue
        pl = p.get('st', {}).get('PL', [0, 0, 0]); m = logs.get(p['n'])
        if m is None:
            if pl[0] + pl[1]: bad.append(f"{y} {p['n']}: リーグ戦 {pl} だが試合ごとの記録がない")
            continue
        o = [sum(1 for x in m if x[1]), sum(1 for x in m if not x[1]), sum(x[3] for x in m)]
        if o != pl: bad.append(f"{y} {p['n']}: リーグ戦 {pl}、試合ごとの記録の合計は {o}")
if bad:
    print('NG'); print('\n'.join(bad)); sys.exit(1)
print(f'OK  シーズン別スカッド {len(SQ)} シーズン：先発の合計・得点・リーグ戦の記録・背番号・国コード')
