#!/usr/bin/env python3
"""season.json の next.h2h（次の相手との過去の対戦）を h2h.json にためる。

  python3 tools/h2h_archive.py             # いまの season.json の next.h2h を h2h.json に足す
  python3 tools/h2h_archive.py --history   # season.json のgit履歴をさかのぼって全部足す（初回用）

- next.h2h は次の試合の相手が変わるたびに入れ替わるため、試合が終わると消える。試合後ページの HEAD TO HEAD で使えるように相手ごとにためておく。
- 形：{相手: [{d, s, c, h, sc, r}...新しい順]}。同じ日付は1件にまとめる（新しい取得を優先）。
- 2022年8月以降の試合は index.html が meta.json / matchstats.json から自分で組み立てるので、ここは主に古い対戦の保管用。h2h.json は手で編集しない。
"""
import json, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'h2h.json')


def merge(acc, season):
    n = (season or {}).get('next') or {}
    o, hh = n.get('o'), n.get('h2h')
    if not o or not hh: return 0
    cur = {x['d']: x for x in acc.get(o, [])}
    k = 0
    for x in hh:
        if x.get('d') and x.get('sc') and cur.get(x['d']) != x: cur[x['d']] = {f: x[f] for f in ('d', 's', 'c', 'h', 'sc', 'r') if f in x}; k += 1
    acc[o] = sorted(cur.values(), key=lambda x: x['d'], reverse=True)
    return k


def main():
    try: acc = json.load(open(OUT, encoding='utf-8'))
    except Exception: acc = {}
    k = 0
    if '--history' in sys.argv:
        for r in reversed(subprocess.check_output(['git', 'log', '--format=%h', '--', 'season.json'], cwd=ROOT, text=True).split()):
            try: k += merge(acc, json.loads(subprocess.check_output(['git', 'show', r + ':season.json'], cwd=ROOT, text=True, stderr=subprocess.DEVNULL)))
            except Exception: pass
    k += merge(acc, json.load(open(os.path.join(ROOT, 'season.json'), encoding='utf-8')))
    if k:
        with open(OUT, 'w', encoding='utf-8') as f: json.dump(acc, f, ensure_ascii=False, indent=1, sort_keys=True); f.write('\n')
    print('h2h.json: +%d件（%d クラブ）' % (k, len(acc)))


if __name__ == '__main__':
    main()
