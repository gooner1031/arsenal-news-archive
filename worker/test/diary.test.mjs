// みんなの観戦録のテスト。node --test test/ で実行（依存なし。D1 は Node の SQLite で代用）
import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../src/logic.js';
import { makeEnv, installCaches } from './local.mjs';

installCaches(false);
const worker = (await import('../src/index.js')).default;
const ORIGIN = 'https://gooner1031.github.io', KEY = 'local-admin-key-0000';
function api(env) {
  const call = async (method, path, body, ip, origin) => {
    const r = await worker.fetch(new Request('https://x' + path, { method, headers: { origin: origin === undefined ? ORIGIN : origin, 'cf-connecting-ip': ip || '10.0.0.1', 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }), env, { waitUntil() {} });
    return { status: r.status, ...(await r.json()) };
  };
  return { get: p => call('GET', p), adm: (b, ip, origin) => call('POST', '/api/diary/admin', { key: KEY, ...b }, ip || '10.9.9.9', origin) };
}
const art = { act: 'save', m: '2026-12-09', o: 'レアル・マドリード', title: '2-4。それでも前半の20分は本物だった', name: 'グナ島', body: '## 前半\n\n立ち上がりは**完璧**だった。\n\n- サカの仕掛け\n- ライスの回収\n\n後半は別の試合。' };

test('入力のルール：タイトル・本文は必須、長さの上限、試合の日付の形', () => {
  assert.equal(L.dIn(art).title, art.title);
  assert.equal(L.dIn({ ...art, title: ' ' }).err, 'タイトルは1〜80文字です');
  assert.equal(L.dIn({ ...art, title: 'あ'.repeat(81) }).err, 'タイトルは1〜80文字です');
  assert.equal(L.dIn({ ...art, body: '\n \n' }).err, '本文を入力してください');
  assert.equal(L.dIn({ ...art, body: 'あ'.repeat(20001) }).err, '本文は20000文字までです');
  assert.equal(L.dIn({ ...art, body: 'あ'.repeat(20000) }).err, undefined);
  assert.equal(L.dIn({ ...art, name: 'あ'.repeat(21) }).err, '名前は20文字までです');
  assert.equal(L.dIn({ ...art, m: '12/9' }).err, '試合の日付が正しくありません');
  assert.equal(L.dIn({ ...art, m: '2026-13-40' }).err, '試合の日付が正しくありません');
  assert.deepEqual([L.dIn({ ...art, m: '' }).m, L.dIn({ ...art, m: '' }).o], ['', '']);   // 試合なしなら相手も持たない
  assert.equal(L.dIn({ ...art, body: 'a\n\n\n\n\nb  \nc' }).body, 'a\n\nb\nc');
});

test('一覧用の先頭：見出しや箇条書きの記号を外して90文字', () => {
  assert.equal(L.dExcerpt(art.body), '前半 立ち上がりは完璧だった。 サカの仕掛け ライスの回収 後半は別の試合。');
  assert.equal([...L.dExcerpt('あ'.repeat(200))].length, 91);
  assert.equal(L.dExcerpt('1. 最初\n---\n> 引用'), '最初 引用');
});

test('載せる・読む・直す・消す（管理人キーが必要）', async () => {
  const env = makeEnv(), A = api(env);
  assert.deepEqual((await A.get('/api/diary')).items, []);
  assert.equal((await A.adm({ ...art, key: 'wrong-key-000000000' })).status, 401);
  assert.equal((await A.adm(art, '10.9.9.9', 'https://evil.example')).status, 403);
  const r = await A.adm(art);
  assert.equal(r.ok, true);
  assert.equal((await A.adm(art)).status, 409);   // 二度押し
  const l = await A.get('/api/diary');
  assert.equal(l.items.length, 1);
  assert.deepEqual([l.items[0].m, l.items[0].o, l.items[0].name, l.items[0].body], ['2026-12-09', 'レアル・マドリード', 'グナ島', undefined]);
  assert.ok(l.items[0].ex.startsWith('前半 立ち上がり'));
  const e = await A.get('/api/diary/e?id=' + r.id);
  assert.equal(e.e.body, art.body);
  assert.equal((await A.adm({ ...art, id: r.id, title: '直したタイトル' })).ok, true);
  const e2 = await A.get('/api/diary/e?id=' + r.id);
  assert.equal(e2.e.title, '直したタイトル');
  assert.ok(e2.e.upd);
  assert.equal((await A.adm({ ...art, id: 999 })).status, 404);
  assert.equal((await A.adm({ act: 'del', id: r.id })).ok, true);
  assert.equal((await A.get('/api/diary/e?id=' + r.id)).status, 404);
  assert.deepEqual((await A.get('/api/diary')).items, []);
  assert.equal((await A.get('/api/diary/e?id=abc')).status, 400);
});

test('並び順：試合の日付の新しい順（試合なしは書いた日）。長い本文（2万文字）も送れる', async () => {
  const env = makeEnv(), A = api(env);
  await A.adm({ ...art, title: '古い試合', m: '2026-11-01', o: 'チェルシー', body: 'a' });
  await A.adm({ ...art, title: '新しい試合', m: '2026-12-09', body: 'b' });
  await A.adm({ ...art, title: '別の人の同じ試合', m: '2026-12-09', name: 'ノースバンクの人', body: 'c' });
  const long = await A.adm({ ...art, title: '長い', m: '2026-10-01', body: 'あ'.repeat(20000) });
  assert.equal(long.ok, true);
  assert.deepEqual((await A.get('/api/diary')).items.map(x => x.title), ['別の人の同じ試合', '新しい試合', '古い試合', '長い']);
  env.raw.prepare("INSERT INTO diary (m, o, title, body, name, st, ts) VALUES ('', '', '試合なし', 'x', '', 0, ?)").run(Date.parse('2026-11-20T15:30:00Z'));   // 日本時間では 11/21
  assert.deepEqual(L.dDay({ m: '', ts: Date.parse('2026-11-20T15:30:00Z') }), '2026-11-21');
  assert.deepEqual((await A.get('/api/diary')).items.map(x => x.title).slice(2, 4), ['試合なし', '古い試合']);
});

test('管理人キーの間違いは掲示板と合わせて数える（15分に5回で締め出し）', async () => {
  const env = makeEnv(), A = api(env);
  for (let i = 0; i < 5; i++) assert.equal((await A.adm({ ...art, key: 'wrong-key-000000000' }, '10.7.7.7')).status, 401);
  assert.equal((await A.adm(art, '10.7.7.7')).status, 429);
});

test('非公開：誰でも読める一覧・1件には出ない。管理人キーを付けたときだけ読める。あとから公開・非公開を切り替えられる', async () => {
  const env = makeEnv(), A = api(env);
  const pub = await A.adm({ ...art, title: '公開', body: 'p' }), pv = await A.adm({ ...art, title: '自分だけ', body: 'ひみつ', pv: true });
  assert.deepEqual([pub.pv, pv.pv], [false, true]);
  assert.deepEqual((await A.get('/api/diary')).items.map(x => x.title), ['公開']);
  assert.equal((await A.get('/api/diary/e?id=' + pv.id)).status, 404);
  assert.ok(!JSON.stringify(await A.get('/api/diary')).includes('ひみつ'));
  const al = await A.adm({ act: 'list' });
  assert.deepEqual(al.items.map(x => [x.title, !!x.pv]), [['自分だけ', true], ['公開', false]]);
  assert.equal((await A.adm({ act: 'get', id: pv.id })).e.body, 'ひみつ');
  assert.equal((await A.adm({ act: 'list', key: 'wrong-key-000000000' })).status, 401);
  assert.equal((await A.adm({ act: 'get', id: pv.id, key: 'wrong-key-000000000' })).status, 401);
  // 非公開 → 公開
  await A.adm({ ...art, id: pv.id, title: '自分だけ', body: 'ひみつ', pv: false });
  assert.equal((await A.get('/api/diary/e?id=' + pv.id)).e.body, 'ひみつ');
  // 公開 → 非公開（すぐ一覧・1件から消える）
  await A.adm({ ...art, id: pub.id, title: '公開', body: 'p', pv: true });
  assert.deepEqual((await A.get('/api/diary')).items.map(x => x.title), ['自分だけ']);
  assert.equal((await A.get('/api/diary/e?id=' + pub.id)).status, 404);
  assert.equal((await A.adm({ act: 'del', id: pub.id })).ok, true);
  assert.equal((await A.adm({ act: 'get', id: pub.id })).status, 404);
});
