#!/usr/bin/env python3
"""アーセナルと24/25以降に当たったクラブ（Football Archive に載っているクラブ）の、リーグ・国内カップ・CL・EL・カンファレンスリーグの結果を past.json に書く。

  python3 tools/past.py          # 取得して past.json を更新（中身が変わったときだけ書く）
  python3 tools/past.py --dry    # 書かずに要約だけ表示
  python3 tools/past.py --all    # 終わったシーズンも含めて全部取り直す

- 取得元は ESPN の公開データ（キー不要・非公式。league.py / cl_stats.py と同じ）。クラブごとのシーズンの日程（schedule）を1回で取れる。
- 終わったシーズン（24/25・25/26）は一度取ったら取り直さない。今季だけ毎回取り直す。試合が終わったものだけ入れる。
- 形式：clubs[日本語のクラブ名] = {'24/25': {大会の記号: [[日付, 'H'|'A', 相手(ESPNの表記), 得点, 失点], ...新しい順], ...}, ...}
  大会の記号と名前は past.json の comps（下の COMPS）。そのシーズンにそのクラブが出ていない大会（例：2部にいたシーズンの1部）は入れない。
- 相手の日本語表記は tools/past_names.json（ESPNの表記 → 日本語）。無いクラブは英語のまま出る。
- .github/workflows/league.yml が毎日の更新のたびに実行する。past.json は手で編集しない。
"""
import json, os, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'past.json')
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/%s/'
SEASONS = {2024: '24/25', 2025: '25/26', 2026: '26/27'}       # ESPN の season は開幕した年。シーズンが替わったらここに足す
CURRENT = 2026
COMPS = {'eng.1': ['プレミアリーグ', 'Premier League'], 'eng.2': ['チャンピオンシップ', 'Championship'], 'esp.1': ['ラ・リーガ', 'La Liga'],
         'ita.1': ['セリエA', 'Serie A'], 'ger.1': ['ブンデスリーガ', 'Bundesliga'], 'fra.1': ['リーグ・アン', 'Ligue 1'],
         'uefa.champions': ['チャンピオンズリーグ', 'Champions League'], 'uefa.europa': ['ヨーロッパリーグ', 'Europa League'], 'uefa.europa.conf': ['カンファレンスリーグ', 'Conference League'],
         'eng.fa': ['FAカップ', 'FA Cup'], 'eng.league_cup': ['カラバオカップ', 'League Cup'], 'esp.copa_del_rey': ['コパ・デル・レイ', 'Copa del Rey'],
         'ita.coppa_italia': ['コッパ・イタリア', 'Coppa Italia'], 'ger.dfb_pokal': ['DFBポカール', 'DFB-Pokal'], 'fra.coupe_de_france': ['クープ・ドゥ・フランス', 'Coupe de France']}
EURO = ['uefa.champions', 'uefa.europa', 'uefa.europa.conf']
CUPS = {'eng': ['eng.fa', 'eng.league_cup'], 'esp': ['esp.copa_del_rey'], 'ita': ['ita.coppa_italia'], 'ger': ['ger.dfb_pokal'], 'fra': ['fra.coupe_de_france']}
# 日本語のクラブ名（index.html の FAT のキー）: [ESPN の表示名, 見るリーグ（上から試す）]。Football Archive に載っているクラブだけ
CLUBS = {
    'アーセナル': ['Arsenal', ['eng.1']],
    'アストン・ヴィラ': ['Aston Villa', ['eng.1', 'eng.2']], 'ブライトン': ['Brighton & Hove Albion', ['eng.1', 'eng.2']], 'チェルシー': ['Chelsea', ['eng.1']],
    'クリスタル・パレス': ['Crystal Palace', ['eng.1']], 'ハル・シティ': ['Hull City', ['eng.1', 'eng.2']], 'イプスウィッチ': ['Ipswich Town', ['eng.1', 'eng.2']],
    'リヴァプール': ['Liverpool', ['eng.1']], 'マンチェスター・シティ': ['Manchester City', ['eng.1']], 'マンチェスター・ユナイテッド': ['Manchester United', ['eng.1']],
    'ニューカッスル': ['Newcastle United', ['eng.1']], 'トッテナム': ['Tottenham Hotspur', ['eng.1']],
    'パリ・サンジェルマン': ['Paris Saint-Germain', ['fra.1']], 'リール': ['Lille', ['fra.1']],
    'インテル': ['Internazionale', ['ita.1']], 'アタランタ': ['Atalanta', ['ita.1']], 'ナポリ': ['Napoli', ['ita.1']],
    'レアル・マドリード': ['Real Madrid', ['esp.1']], 'アトレティコ・マドリード': ['Atlético Madrid', ['esp.1']],
    'レヴァークーゼン': ['Bayer Leverkusen', ['ger.1']], 'バイエルン': ['Bayern Munich', ['ger.1']], 'ドルトムント': ['Borussia Dortmund', ['ger.1']],
}


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (arsenal-archive past)', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def team_ids(lg):
    ts = get(ESPN % lg + 'teams')['sports'][0]['leagues'][0]['teams']
    return {t['team']['displayName']: t['team']['id'] for t in ts}


def score(c):
    s = c.get('score')
    if isinstance(s, dict):
        s = s.get('value', s.get('displayValue'))
    return int(float(s or 0))


def season_rows(lg, tid, year, me):
    """そのクラブの、そのリーグ・そのシーズンの終わった試合。[日付, H/A, 相手, 得点, 失点] の新しい順"""
    rows = []
    for e in get(ESPN % lg + 'teams/%s/schedule?season=%d' % (tid, year)).get('events', []):
        c = e['competitions'][0]
        if not c['status']['type'].get('completed'):
            continue
        side = {x['homeAway']: x for x in c['competitors']}
        if 'home' not in side or 'away' not in side:
            continue
        h = side['home']['team']['displayName'] == me
        mine, opp = (side['home'], side['away']) if h else (side['away'], side['home'])
        rows.append([e['date'][:10], 'H' if h else 'A', opp['team']['displayName'], score(mine), score(opp)])
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


def main():
    dry, everything = '--dry' in sys.argv, '--all' in sys.argv
    try:
        old = json.load(open(OUT, encoding='utf-8'))
    except Exception:
        old = {}
    oc = old.get('clubs', {})
    ids, clubs, n, failed = {}, {}, 0, []
    for ja, (en, lgs) in CLUBS.items():
        seasons = {}
        for year, label in SEASONS.items():
            keep = oc.get(ja, {}).get(label)
            if keep and year != CURRENT and not everything and isinstance(next(iter(keep.values())), list):
                seasons[label] = keep
                continue
            got = {}
            tid = None                           # クラブの番号はリーグが替わっても同じなので、載っているどのリーグの一覧からでも引ける
            try:
                for l2 in lgs:
                    if l2 not in ids:
                        ids[l2] = team_ids(l2)
                    tid = tid or ids[l2].get(en)
            except Exception as ex:
                print('取れなかった:', ja, label, ex)
                failed.append((ja, label))
            if not tid:
                if keep:
                    seasons[label] = keep
                continue
            home = lgs[0].split('.')[0]
            comps = []                           # 出ていればリーグ → CL・EL・ECL → 国内カップの順（表示は index.html が決める）
            for lg in lgs:
                comps.append(lg)
            comps += EURO + CUPS.get(home, [])
            for c in comps:
                try:
                    rows = season_rows(c, tid, year, en)
                except Exception as ex:
                    if 'HTTP Error 4' not in str(ex):          # その大会に出ていないクラブは 400/404 が返る。それ以外は失敗として前回の値を使う
                        print('取れなかった:', ja, label, c, ex)
                        failed.append((ja, label, c))
                        if keep and c in keep:
                            got[c] = keep[c]
                    continue
                if rows:
                    got[c] = rows
                time.sleep(0.05)
            if got:
                seasons[label] = got
        if seasons:
            clubs[ja] = seasons
            n += sum(len(r) for v in seasons.values() for r in v.values())
    if not clubs or (old and len(clubs) < len(oc) // 2):
        sys.exit('取れたクラブが少なすぎる（%d）。past.json は変えない' % len(clubs))
    used = {r[2] for v in clubs.values() for se in v.values() for rows in se.values() for r in rows}
    try:
        nm = json.load(open(os.path.join(ROOT, 'tools', 'past_names.json'), encoding='utf-8'))
    except Exception:
        nm = {}
    data = {'note': 'tools/past.py が自動で作るファイル。手で編集しない', 'comps': COMPS, 'names': {k: v for k, v in sorted(nm.items()) if k in used}, 'clubs': clubs}
    same = {k: v for k, v in old.items() if k != 'asof'} == data
    print('%d クラブ・%d 試合' % (len(clubs), n), '・変更なし' if same else '', '・取れなかった %d 件' % len(failed) if failed else '')
    if dry or same:
        return
    data['asof'] = time.strftime('%Y-%m-%dT%H:%M:%S+09:00', time.gmtime(time.time() + 9 * 3600))
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
