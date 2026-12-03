#!/usr/bin/env python3
"""Football Archive（https://footballarchive.org/ ・公式動画のリンク集・運営者の許可あり）に、どの試合のページがあるかを fa.json に書く。

  python3 tools/fa_matches.py          # 取得して fa.json を更新（中身が変わったときだけ書く）
  python3 tools/fa_matches.py --dry    # 書かずに要約だけ表示
  python3 tools/fa_matches.py --all    # 終わったシーズンも含めて全部取り直す

- サイトの ▶ を「クラブのシーズンページ」ではなく「その試合のページ」（/m/クラブ-日付-vs-相手）に飛ばすための一覧。
  試合ページの URL は相手名の書き方が一定でない（newcastle-united-fc / lille / hull-city-afc …）ので、こちらで組み立てずに、
  向こうのクラブのシーズンページ（/t/クラブ-2026-27）に並んでいるリンクをそのまま拾う。動画やデータは取り込まない。
- 対象のクラブは index.html の FAT（日本語のクラブ名 → 向こうの URL の名前）。シーズンは下の SEASONS。
- 終わったシーズンは一度取れたら取り直さない。今季だけ毎回取り直す。
- 形式：m['arsenal-2026-27'] = ['2026-11-21-vs-newcastle-united-fc', ...]（クラブ名の後ろの部分だけ・日付順）。
  クラブのシーズンのキーが無い＝取れていない（index.html はシーズンページに飛ばす）。キーがあって試合が無い＝向こうにまだ載っていない（▶ を出さない）。
- 取れなかったページ、リンクが1つも見つからなくなったページは、前の内容を残す。
- アーセナルだけは 2000-01 までさかのぼって見る（OLD・シーズン別スカッドのページの「試合結果」タブ用）。向こうにページが無いシーズンはキーを作らない（リンクを出さない）。
  古いシーズンは、まだ取れていないとき・月曜（日本時間）・--all のときだけ取り直す（向こうに試合ページが増えることがあるため）。
- .github/workflows/league.yml が毎日の更新のたびに実行する。fa.json は手で編集しない。
"""
import json, os, re, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'fa.json')
BASE = 'https://footballarchive.org/t/'
SEASONS = ['2024-25', '2025-26', '2026-27']     # past.py の SEASONS と同じ範囲。シーズンが替わったらここに足す
CURRENT = '2026-27'
OLD = {'arsenal': ['%d-%02d' % (y, (y + 1) % 100) for y in range(2000, 2024)]}     # クラブごとの、SEASONS より前に見るシーズン（アーセナルだけ）


def slugs():
    """index.html の FAT から、向こうの URL の名前（重複なし・順番どおり）。"""
    src = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const FAT=\{(.*?)\};', src, re.S)
    if not m: raise SystemExit('index.html に FAT が見つかりません')
    out = []
    for s in re.findall(r"'[^']+'\s*:\s*'([a-z0-9-]+)'", m.group(1)):
        if s not in out: out.append(s)
    return out


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (arsenal-archive fa-links)', 'Accept': 'text/html'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode('utf-8', 'replace')


def matches(html, slug):
    """ページ内の /m/クラブ-YYYY-MM-DD-vs-相手 のリンクから、クラブ名の後ろの部分を日付順で返す。"""
    found = set(re.findall(r'/m/' + re.escape(slug) + r'-(\d{4}-\d\d-\d\d-vs-[a-z0-9-]+)', html))
    return sorted(found)


def main():
    dry, full = '--dry' in sys.argv, '--all' in sys.argv
    try: old = json.load(open(OUT, encoding='utf-8'))
    except Exception: old = {}
    om = old.get('m') or {}
    new, fails = {}, []
    monday = datetime.now(timezone(timedelta(hours=9))).weekday() == 0
    for slug in slugs():
        old = OLD.get(slug, [])
        for se in old + SEASONS:
            key = slug + '-' + se
            if se != CURRENT and not full and om.get(key) and not (se in old and monday):
                new[key] = om[key]; continue
            try:
                got = matches(get(BASE + key), slug)
            except urllib.error.HTTPError as e:
                if e.code == 404:            # そのシーズンのページが向こうに無い（例：そのシーズンは掲載していないクラブ）
                    if key in om: new[key] = om[key]
                    continue
                fails.append(key + ' ' + str(e)); got = None
            except Exception as e:
                fails.append(key + ' ' + str(e)); got = None
            if got is None or (not got and om.get(key)):   # 取れない・急に空になった → 前の内容を残す
                if key in om: new[key] = om[key]
            else:
                new[key] = got
            time.sleep(0.3)
    n = sum(len(v) for v in new.values())
    print('クラブ×シーズン %d / 試合ページ %d / 失敗 %d' % (len(new), n, len(fails)))
    for f in fails[:10]: print('  失敗:', f)
    if not new: raise SystemExit('1つも取れませんでした（fa.json は変えません）')
    if new != om and not dry:
        out = {'note': 'tools/fa_matches.py が自動で作るファイル。手で編集しない',
               'm': dict(sorted(new.items())),
               'asof': datetime.now(timezone(timedelta(hours=9))).strftime('%Y-%m-%dT%H:%M:%S+09:00')}
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':')); f.write('\n')
        print('fa.json を更新しました')
    if len(fails) > len(slugs()): raise SystemExit('失敗が多すぎます')


if __name__ == '__main__':
    main()
