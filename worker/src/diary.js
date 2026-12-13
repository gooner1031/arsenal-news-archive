// みんなの観戦録（試合を観た人の記事）。読むのは誰でも、載せる・直す・消すのは管理人だけ（掲示板と同じ管理人キー）。
//   GET  /api/diary            一覧（本文は先頭だけ。60秒ずつ使い回す）
//   GET  /api/diary/e?id=      1件（本文つき）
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
const item = x => ({ ...row(x), ex: L.dExcerpt(x.body), len: [...x.body].length });
const validId = n => Number.isInteger(n) && n > 0;

export async function list(env) {
  return cached('diary-list', 60, async () => {
    const r = await env.DB.prepare('SELECT id, m, o, title, body, name, ts, upd FROM diary WHERE st = 0 ORDER BY id DESC LIMIT 300').all();
    return { now: Date.now(), items: L.dSort(r.results.map(item)) };
  });
}

export async function entry(env, id) {
  return cached('diary-e-' + id, 60, async () => {
    const x = await env.DB.prepare('SELECT id, m, o, title, body, name, ts, upd FROM diary WHERE id = ? AND st = 0').bind(id).first();
    return x ? { now: Date.now(), e: { ...row(x), body: x.body } } : null;
  });
}

export async function admin(env, b, iph) {
  const a = await auth(env, b.key, iph);
  if (!a.ok) return a;
  const now = Date.now(), act = b.act;
  if (act === 'list') {
    const r = await env.DB.prepare('SELECT id, m, o, title, body, name, st, ts, upd FROM diary WHERE st IN (0, 1) ORDER BY id DESC LIMIT 300').all();
    return { ok: true, now, items: L.dSort(r.results.map(item)) };
  }
  if (act === 'get') {
    const id = +b.id;
    if (!validId(id)) return { err: '入力が正しくありません' };
    const x = await env.DB.prepare('SELECT id, m, o, title, body, name, st, ts, upd FROM diary WHERE id = ? AND st IN (0, 1)').bind(id).first();
    return x ? { ok: true, now, e: { ...row(x), body: x.body } } : { err: '観戦録が見つかりません', code: 404 };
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
    await drop('diary-list', 'diary-e-' + id);
    return { ok: true, id, pv: !!st };
  }
  if (act === 'del') {
    const id = +b.id;
    if (!validId(id)) return { err: '入力が正しくありません' };
    await env.DB.prepare('UPDATE diary SET st = 3, upd = ? WHERE id = ?').bind(now, id).run();
    await drop('diary-list', 'diary-e-' + id);
    return { ok: true };
  }
  return { err: '操作が正しくありません' };
}
