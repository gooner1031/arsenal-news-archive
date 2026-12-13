// みんなの観戦録（試合を観た人の記事）。読むのは誰でも、載せる・直す・消すのは管理人だけ（掲示板と同じ管理人キー）。
//   GET  /api/diary            一覧（本文は先頭だけ。60秒ずつ使い回す）
//   GET  /api/diary/e?id=&dev= 1件（本文・いいねの数・コメント欄のスレッド番号 t。コメントは掲示板と同じ /api/board/t・/api/board/post で読み書きする）
//   POST /api/diary/like {id, dev, on}   いいね（on: false で取り消し）
//   POST /api/diary/admin {key, act, …}   act: save（id があれば直す・なければ新しく載せる。pv = 非公開）/ del / list・get（非公開のものも含めて読む）
// 非公開（st = 1）の観戦録は、誰でも読める一覧・1件・試合ページには出さない。管理人キーを付けた list・get でだけ返す（使い回しの控えにも入れない）。
// 入力のルールは logic.js（dIn）。本文は書いたままの文字で保存し、見出し（#）や強調（**）はサイト側で整えて表示する。
import * as L from './logic.js';
import { auth } from './board.js';

const CK = 'https://ana-vote.cache/';
const drop = (...keys) => Promise.all(keys.map(k => caches.default.delete(new Request(CK + k))));
async function cached(key, ttl, fn) {
  const c = caches.default, k = new Request(CK + key);
  const hit = await c.match(k);
  if (hit) return hit.json();
  const v = await fn();
  await c.put(k, new Response(JSON.stringify(v), { headers: { 'cache-control': 'public, max-age=' + ttl } }));
  return v;
}
const row = x => ({ id: x.id, m: x.m || '', o: x.o || '', title: x.title, name: x.name || '', ts: x.ts, upd: x.upd || null, ...(x.st === 1 ? { pv: true } : {}) });
const item = x => ({ ...row(x), ex: L.dExcerpt(x.body), len: [...x.body].length, nl: x.nl || 0, nc: x.nc || 0 });
const validId = n => Number.isInteger(n) && n > 0;
// 一覧用：いいねの数（nl）と、公開中のコメントの数（nc）も一緒に読む
const LSEL = 'SELECT d.id, d.m, d.o, d.title, d.body, d.name, d.st, d.ts, d.upd, (SELECT COUNT(*) FROM dlike k WHERE k.d = d.id) AS nl, COALESCE((SELECT b.nc FROM dlink l JOIN bthread b ON b.id = l.t WHERE l.d = d.id), 0) AS nc FROM diary d ';
const tTitle = title => { const a = [...title]; return '観戦録「' + (a.length > 60 ? a.slice(0, 60).join('') + '…' : title) + '」'; };

// 観戦録のコメント欄：掲示板のスレッド（tag = diary）を1つ持たせる。なければ作る。公開中だけ開け、非公開・削除のあいだは閉じる（del = 1。コメントは残る）
async function comThread(env, id, title, open) {
  const now = Date.now();
  let l = await env.DB.prepare('SELECT t FROM dlink WHERE d = ?').bind(id).first();
  if (!l) {
    if (!open) return null;
    const r = await env.DB.prepare("INSERT INTO bthread (kind, tag, title, title_en, body, body_en, pin, nocom, del, ts, last) VALUES ('talk', 'diary', ?, '', '', '', 0, 0, 0, ?, ?)").bind(tTitle(title), now, now).run();
    await env.DB.prepare('INSERT OR IGNORE INTO dlink (d, t) VALUES (?, ?)').bind(id, r.meta && r.meta.last_row_id).run();
    l = await env.DB.prepare('SELECT t FROM dlink WHERE d = ?').bind(id).first();
    return l ? l.t : null;
  }
  await env.DB.prepare('UPDATE bthread SET title = ?, del = ? WHERE id = ?').bind(tTitle(title), open ? 0 : 1, l.t).run();
  await drop('board-t-' + l.t + '-0');
  return open ? l.t : null;
}
const likeN = async (env, id) => ((await env.DB.prepare('SELECT COUNT(*) AS n FROM dlike WHERE d = ?').bind(id).first()) || { n: 0 }).n;
const liked = async (env, id, dev) => !!(dev && await env.DB.prepare('SELECT 1 AS x FROM dlike WHERE d = ? AND dev = ?').bind(id, dev).first());

export async function list(env) {
  return cached('diary-list', 60, async () => {
    const r = await env.DB.prepare(LSEL + 'WHERE d.st = 0 ORDER BY d.id DESC LIMIT 300').all();
    return { now: Date.now(), items: L.dSort(r.results.map(item)) };
  });
}

// 1件：本文・コメント欄のスレッド番号（t）・いいねの数（nl）。dev を付けると、その端末がいいね済みか（liked）も返す
export async function entry(env, id, dev) {
  const j = await cached('diary-e-' + id, 60, async () => {
    const x = await env.DB.prepare('SELECT id, m, o, title, body, name, ts, upd FROM diary WHERE id = ? AND st = 0').bind(id).first();
    return x ? { now: Date.now(), e: { ...row(x), body: x.body, t: await comThread(env, id, x.title, true), nl: await likeN(env, id) } } : null;
  });
  return j ? { ...j, e: { ...j.e, liked: await liked(env, id, dev) } } : null;
}

// いいね（1端末1回。もう一度押すと取り消し）。公開中の観戦録だけ
export async function like(env, b, iph) {
  const id = +b.id, dev = b.dev;
  if (!validId(id) || !L.validDev(dev)) return { err: '入力が正しくありません' };
  const x = await env.DB.prepare('SELECT id FROM diary WHERE id = ? AND st = 0').bind(id).first();
  if (!x) return { err: '観戦録が見つかりません', code: 404 };
  if (b.on === false) await env.DB.prepare('DELETE FROM dlike WHERE d = ? AND dev = ?').bind(id, dev).run();
  else {
    const cap = await env.DB.prepare('SELECT COUNT(*) AS n FROM dlike WHERE d = ? AND iph = ? AND dev != ?').bind(id, iph, dev).first();
    if (cap && cap.n >= L.IP_CAP) return { err: '同じ回線からのいいねが多すぎます', code: 429 };
    await env.DB.prepare('INSERT OR IGNORE INTO dlike (d, dev, iph, ts) VALUES (?, ?, ?, ?)').bind(id, dev, iph, Date.now()).run();
  }
  await drop('diary-list', 'diary-e-' + id);
  return { ok: true, nl: await likeN(env, id), liked: b.on !== false };
}

export async function admin(env, b, iph) {
  const a = await auth(env, b.key, iph);
  if (!a.ok) return a;
  const now = Date.now(), act = b.act;
  if (act === 'list') {
    const r = await env.DB.prepare(LSEL + 'WHERE d.st IN (0, 1) ORDER BY d.id DESC LIMIT 300').all();
    return { ok: true, now, items: L.dSort(r.results.map(item)) };
  }
  if (act === 'get') {
    const id = +b.id;
    if (!validId(id)) return { err: '入力が正しくありません' };
    const x = await env.DB.prepare('SELECT id, m, o, title, body, name, st, ts, upd FROM diary WHERE id = ? AND st IN (0, 1)').bind(id).first();
    if (!x) return { err: '観戦録が見つかりません', code: 404 };
    const pub = x.st === 0;
    return { ok: true, now, e: { ...row(x), body: x.body, t: pub ? await comThread(env, id, x.title, true) : null, nl: await likeN(env, id), liked: pub && await liked(env, id, L.validDev(b.dev) ? b.dev : '') } };
  }
  if (act === 'save') {
    const st = b.pv ? 1 : 0;
    const v = L.dIn(b);
    if (v.err) return { err: v.err };
    let id = b.id == null || b.id === '' ? 0 : +b.id;
    if (id) {
      if (!validId(id)) return { err: '入力が正しくありません' };
      const r = await env.DB.prepare('UPDATE diary SET m = ?, o = ?, title = ?, body = ?, name = ?, st = ?, upd = ? WHERE id = ? AND st IN (0, 1)').bind(v.m, v.o, v.title, v.body, v.name, st, now, id).run();
      if (!(r.meta && r.meta.changes)) return { err: '観戦録が見つかりません', code: 404 };
    } else {
      // 送信ボタンの二度押しで同じ記事が2つ載らないようにする
      const dup = await env.DB.prepare('SELECT id FROM diary WHERE st IN (0, 1) AND title = ? AND body = ? LIMIT 1').bind(v.title, v.body).first();
      if (dup) return { err: '同じ内容の観戦録がすでにあります', code: 409 };
      const r = await env.DB.prepare('INSERT INTO diary (m, o, title, body, name, st, dev, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)').bind(v.m, v.o, v.title, v.body, v.name, st, '', now).run();
      id = r.meta && r.meta.last_row_id;
    }
    await comThread(env, id, v.title, !st);   // 非公開にしたらコメント欄も閉じる（公開に戻せばコメントも戻る）
    await drop('diary-list', 'diary-e-' + id);
    return { ok: true, id, pv: !!st };
  }
  if (act === 'del') {
    const id = +b.id;
    if (!validId(id)) return { err: '入力が正しくありません' };
    await env.DB.prepare('UPDATE diary SET st = 3, upd = ? WHERE id = ?').bind(now, id).run();
    await comThread(env, id, '', false);
    await drop('diary-list', 'diary-e-' + id);
    return { ok: true };
  }
  return { err: '操作が正しくありません' };
}
