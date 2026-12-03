#!/usr/bin/env python3
"""試合後のまとめ画像（スコア・得点者・xG・スタッツ・MOM・みんなの採点を1枚に）を自動で作る。

  python3 tools/match_summary.py                 # 直近の試合のうち、描き直しが必要なものを描く
  python3 tools/match_summary.py --due           # 描く必要があるかだけ調べる（ブラウザ不要・数秒）。Actions の出力に due=1
  python3 tools/match_summary.py --day 2026-12-02 --force   # 試合を指定して描き直す

- 絵はサイト本体（index.html の sumShData / sumShDraw。試合ページの「試合のまとめを画像で保存・共有」と同じもの）を
  ブラウザで動かして描く。1080×1350、日本語・英語 × ライト・ダークの4枚を s/sum/<試合日>-<ja|en>-<light|dark>.png に置く。
- 一覧は s/sum/index.json（投稿文・リンクつき）。drafts.html（管理用の下書きページ）の一番上に出る。自動投稿はしない。
- 対象は試合日から DAYS 日以内の試合。中身（matchstats.json のその試合・採点の集計・絵のデザイン）が変わったときだけ描き直す。
  xG や公式MOM があとから入ったとき、採点の受付が終わったとき（試合終了の12時間後）に、同じファイル名で上書きされる。
- 採点とみんなのMOTMは受付終了後だけ入る（受付中は送信した人にしか平均を見せない決まり）。集計サーバーに届かないときは採点なしで描く。
- 残すのは新しい順に KEEP 試合分。古い画像は消す。

必要なもの: pip install playwright pillow && python3 -m playwright install chromium
"""
import argparse, base64, hashlib, io, json, os, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 's', 'sum')
MF = os.path.join(OUT, 'index.json')
JST = timezone(timedelta(hours=9))
DAYS = 4            # 試合日からこの日数までは、中身が変わったら描き直す
KEEP = 6            # 残す試合の数
FT_AFTER = 115      # キックオフから試合終了とみなすまで（分）。worker/src/logic.js と同じ
RATE_HOURS = 12     # 採点の受付時間（試合終了から）。worker/src/logic.js と同じ
VARIANTS = [(l, t) for l in ('ja', 'en') for t in ('light', 'dark')]


def load(name, default=None):
    try:
        with open(os.path.join(ROOT, name), encoding='utf-8') as f: return json.load(f)
    except Exception:
        return default


def design():
    """絵のデザインの版。index.html の SUM-BEGIN〜SUM-END が変わると変わる。"""
    try:
        s = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    except Exception:
        return ''
    m = re.search(r'/\* SUM-BEGIN \*/(.*?)/\* SUM-END \*/', s, re.S)
    return hashlib.sha1((m.group(1) if m else '').encode()).hexdigest()[:8]


def kickoff(d, season):
    """キックオフ（season.json の results の jst）。無ければ試合日の翌日 0:00 JST とみなす。"""
    r = next((x for x in (season or {}).get('results', []) if x.get('d') == d and x.get('jst')), None)
    if r:
        try: return datetime.fromisoformat(r['jst']).replace(tzinfo=JST)
        except ValueError: pass
    return datetime.fromisoformat(d).replace(tzinfo=JST) + timedelta(days=1)


def api_url():
    return ((load('vote-api.json', {}) or {}).get('url') or '').rstrip('/')


def rate_sig(d, ko, now, old, cache):
    """採点の集計の印。受付終了前は ''。終了後は集計サーバーの /api/season（受付が終わった試合だけ）から取る。
    届かないとき・まだ出ていないときは前回の印のまま（描き直しを繰り返さない）。"""
    close = ko + timedelta(minutes=FT_AFTER, hours=RATE_HOURS)
    prev = (old or {}).get('rsig', '')
    if now < close: return ''
    if prev: return prev            # 受付終了後の集計は変わらない
    api = api_url()
    if not api: return prev
    y = int(d[:4]) if int(d[5:7]) >= 8 else int(d[:4]) - 1
    if y not in cache:
        try:
            rq = urllib.request.Request(f'{api}/api/season?y={y}', headers={'User-Agent': 'arsenal-news-archive match_summary'})
            with urllib.request.urlopen(rq, timeout=20) as r: cache[y] = json.load(r)
        except Exception as e:
            print(f'採点の集計を取れませんでした（{type(e).__name__}）。前回のまま'); cache[y] = None
    x = next((m for m in ((cache[y] or {}).get('matches') or []) if m.get('m') == d), None)
    if not x: return prev
    return hashlib.sha1(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:8]


def plan(day=None, force=False, now=None):
    """描く試合の一覧 [(d, sig, rsig)] と、いまの一覧（manifest）。"""
    now = now or datetime.now(timezone.utc)
    ms, season = load('matchstats.json', {}) or {}, load('season.json', {}) or {}
    man = load(os.path.join('s', 'sum', 'index.json'), {}) or {}
    old = {x['d']: x for x in man.get('list', [])}
    since = (now.astimezone(JST) - timedelta(days=DAYS)).strftime('%Y-%m-%d')
    ver, cache, todo = design(), {}, []
    for d in sorted(ms):
        S = ms[d]
        if not re.fullmatch(r'\d+-\d+', S.get('sc') or ''): continue
        if day: 
            if d != day: continue
        elif d < since: continue
        rs = rate_sig(d, kickoff(d, season), now, old.get(d), cache)
        sig = hashlib.sha1((ver + json.dumps(S, ensure_ascii=False, sort_keys=True) + rs).encode()).hexdigest()[:10]
        o = old.get(d)
        have = o and all(os.path.exists(os.path.join(OUT, f)) for f in (o.get('img') or {'': 'x'}).values())
        if force or not o or o.get('sig') != sig or not have:
            todo.append((d, sig, rs))
    return todo, man


def serve():
    import http.server, socketserver, threading
    from functools import partial
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    s = socketserver.TCPServer(('127.0.0.1', 0), partial(Q, directory=ROOT))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def shrink(png):
    """色数の少ない絵なので、パレット化して小さくする（見た目はほぼ変わらない）。"""
    try:
        from PIL import Image
    except ImportError:
        return png
    im = Image.open(io.BytesIO(png)).convert('RGB').quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    b = io.BytesIO(); im.save(b, 'PNG', optimize=True)
    return b.getvalue() if len(b.getvalue()) < len(png) else png


# ブラウザの中で動かす：採点を読み（届けば）、ライト・ダークの2枚を描いて返す
DRAW = r"""async ([d, wantRate]) => {
  if (wantRate) { try { await Promise.race([pvApi().then(api => api ? pvLoad(d) : null), new Promise(r => setTimeout(r, 15000))]); } catch (e) {} }
  const o = sumShData(d); if (!o) return null;
  await pvShFonts(JSON.stringify(o)); const ico = await pvShIcon();
  const png = dark => sumShDraw(o, pvShPal(dark), ico).toDataURL('image/png').split(',')[1];
  return {light: png(false), dark: png(true), text: o.text, url: shareLink(o.hash, /^#match-/.test(o.hash) ? 'r' : ''), rated: o.top.length > 0, got: !!PV[d], mom: o.mom.length, xg: o.st.some(x => x.xg)};
}"""


def render(todo, man, now=None):
    from playwright.sync_api import sync_playwright
    now = now or datetime.now(timezone.utc)
    ms = load('matchstats.json', {}) or {}
    os.makedirs(OUT, exist_ok=True)
    items = {x['d']: x for x in man.get('list', [])}
    srv = serve(); base = f'http://127.0.0.1:{srv.server_address[1]}/'
    api = api_url()
    allow = lambda u: u.startswith(base) or 'fonts.googleapis.com' in u or 'fonts.gstatic.com' in u or (api and u.startswith(api + '/api/m?'))
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None)
        for lang in ('ja', 'en'):
            ctx = b.new_context(viewport={'width': 1080, 'height': 1350})
            ctx.add_init_script("try{localStorage.setItem('ana-lang','%s')}catch(e){}" % lang)
            ctx.route('**/*', lambda r: r.continue_() if allow(r.request.url) else r.abort())
            pg = ctx.new_page()
            pg.goto(base + '#fixtures')
            pg.wait_for_function("typeof POSTS!=='undefined'&&typeof META!=='undefined'&&META&&typeof MSTAT!=='undefined'&&Object.keys(MSTAT).length>0&&typeof sumShDraw==='function'&&SEA", timeout=60000)
            for d, sig, rs in todo:
                r = pg.evaluate(DRAW, [d, bool(rs)])
                if not r:
                    print(f'{d}: 描けませんでした（{lang}）'); continue
                S = ms[d]
                it = items.setdefault(d, {'d': d})
                # 採点を取りに行ったのに集計サーバーに届かなかったときは、印を空にして次の実行でもう一度描く
                miss = bool(rs) and not r['got']
                it.update({'o': S.get('o', ''), 'c': S.get('c', ''), 'ha': S.get('ha', ''), 'sc': S.get('sc', ''), 'sig': '' if miss else sig,
                           'rsig': '' if miss else rs, 'rated': r['rated'], 'mom': r['mom'], 'xg': r['xg'], 'url': r['url']})
                changed = it.setdefault('text', {}).get(lang) != r['text']
                it['text'][lang] = r['text']
                for th in ('light', 'dark'):
                    fn, png = f'{d}-{lang}-{th}.png', shrink(base64.b64decode(r[th]))
                    try: same = open(os.path.join(OUT, fn), 'rb').read() == png
                    except OSError: same = False
                    if not same:
                        changed = True
                        with open(os.path.join(OUT, fn), 'wb') as f: f.write(png)
                    it.setdefault('img', {})[f'{lang}-{th}'] = fn
                if changed or 'at' not in it: it['at'] = now.astimezone(JST).strftime('%Y-%m-%d %H:%M')   # 絵か文が変わったときだけ更新時刻を変える
                print(f'{d} {lang}: 採点{"あり" if r["rated"] else "なし"}・MOM {r["mom"]}件・xG{"あり" if r["xg"] else "なし"}')
            ctx.close()
        b.close()
    srv.shutdown()
    lst = sorted((x for x in items.values() if x.get('img')), key=lambda x: x['d'], reverse=True)[:KEEP]
    keep = {f for x in lst for f in x['img'].values()} | {'index.json'}
    for fn in os.listdir(OUT):
        if fn not in keep: os.remove(os.path.join(OUT, fn))
    with open(MF, 'w', encoding='utf-8') as f:
        json.dump({'note': '試合後のまとめ画像（自動生成・自動投稿はしない）。drafts.html で確認。作るのは tools/match_summary.py', 'list': lst}, f, ensure_ascii=False, indent=1)
        f.write('\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--due', action='store_true'); ap.add_argument('--day'); ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    todo, man = plan(a.day or None, a.force)
    print('描き直す試合：' + (', '.join(d for d, _, _ in todo) or 'なし'))
    if a.due:
        if todo and os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f: f.write('due=1\n')
        return 0
    if todo: render(todo, man)
    return 0


if __name__ == '__main__':
    sys.exit(main())
