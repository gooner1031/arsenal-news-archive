#!/usr/bin/env python3
"""選手ページの「利き足」「身長」を profiles.json に入れる（ft・ht）。背番号（no）は照合だけして書き換えない。

出典はプレミアリーグ公式サイト（premierleague.com）の選手データ（今季のプレミアリーグ登録）。
選手IDは FPL の公開データの code を使う（tools/career_stats.py と同じ）。

  python3 tools/pl_bio.py           # 取得して profiles.json を更新
  python3 tools/pl_bio.py --check   # 書き込まず、取れた値と食い違いだけ出す

- ft＝利き足（"R" 右・"L" 左・"B" 両足）、ht＝身長（cm）。profiles.json 直下の bioAsof に確認した日を入れる。
- 公式に値が無い・選手が見つからないときは、その項目を入れない（前の値も消さない）。推測で埋めない。
- 背番号が profiles.json と食い違うときは表示だけ（背番号は手で直す）。
- 新しい選手を profiles.json に足したときと、移籍期間の後に回す。
"""
import argparse, json, os, sys, unicodedata, urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FN = os.path.join(ROOT, 'profiles.json')
UA = {'User-Agent': 'football-stats-reader/1.0 (occasional script; python-urllib)'}
FPL = 'https://fantasy.premierleague.com/api/bootstrap-static/'
PLAPI = 'https://sdp-prem-prod.premier-league-prod.pulselive.com/api/v1/competitions/8/seasons/%d/players/%d'
FPLNAME = {'Ben White': 'Benjamin White'}
FOOT = {'right': 'R', 'left': 'L', 'both': 'B'}
JST = timezone(timedelta(hours=9))


def getj(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode('utf-8'))


def norm(x):
    x = x.replace('ø', 'o').replace('Ø', 'O').replace('ß', 'ss')
    return ''.join(c for c in unicodedata.normalize('NFD', x) if unicodedata.category(c) != 'Mn').lower().replace('-', ' ')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    now = datetime.now(JST)
    season = now.year if now.month >= 7 else now.year - 1
    prof = json.load(open(FN, encoding='utf-8'))
    els = [x for x in getj(FPL)['elements'] if x.get('team_code') == 3]
    full = lambda x: set(norm(x['first_name'] + ' ' + x['second_name']).split())
    miss, n = [], 0
    for e, v in prof['players'].items():
        t = set(norm(FPLNAME.get(e, e)).split())
        hit = [x for x in els if t <= full(x) or full(x) <= t]
        if len(hit) != 1:
            hit = [x for x in els if set(norm(x['web_name']).replace('.', ' ').split()) <= t and norm(x['first_name']).split()[0] in t]
        if len(hit) != 1:
            miss.append('%s（公式IDが分からない）' % e)
            continue
        try:
            d = getj(PLAPI % (season, hit[0]['code']))
        except Exception as x:
            miss.append('%s（公式データが読めない: %s）' % (e, x))
            continue
        if norm(d['name']['display']).split()[-1] not in t:
            miss.append('%s（公式の名前が違う: %s）' % (e, d['name']['display']))
            continue
        ft, ht = FOOT.get((d.get('preferredFoot') or '').lower()), d.get('height')
        ht = ht if isinstance(ht, int) and 150 <= ht <= 210 else None
        if d.get('shirtNum') and str(d['shirtNum']) != str(v.get('no')):
            print('  背番号が違う: %s サイト%s／公式%s' % (e, v.get('no'), d['shirtNum']))
        if not ft or not ht:
            miss.append('%s（%s）' % (e, '・'.join(k for k, y in (('利き足', ft), ('身長', ht)) if not y)))
        print('  %-22s %s %s' % (e, ft or '-', ht or '-'))
        if ft:
            v['ft'] = ft
        if ht:
            v['ht'] = ht
        n += 1
    for m in miss:
        print('  入れられなかった: ' + m)
    if a.check:
        return
    prof['bioAsof'] = now.strftime('%Y-%m-%d')
    s = json.dumps(prof, ensure_ascii=False, indent=1)
    open(FN, 'w', encoding='utf-8').write(s)
    print('%d人分を profiles.json に書いた' % n)


if __name__ == '__main__':
    sys.exit(main())
