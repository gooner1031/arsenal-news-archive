# 負傷者の一覧（profiles.json の inj・injx）

サイトの「負傷者と復帰の見込み」（`#injuries`）、ホームの「✚ 負傷者」の行、選手ページの「✚ 負傷中」の箱が読むデータ。
毎日の負傷者タスク（16:20）が更新する。

## inj（必須・今までどおり）
`"inj": {"<profiles.json の英語名>": "<部位・復帰の見込みを短く。日本語>"}` と `"injAsof": "YYYY-MM-DD"`。
いま離脱している選手だけを入れる（復帰した選手は消す。出場停止は入れない）。

## injx（一覧に出す詳しい情報。任意）
`inj` にいる選手ごとに、同じ英語名で入れる。`inj` から消した選手は `injx` からも消す。

```json
"injx": {
 "Bukayo Saka": {
  "of": "<この選手の inj の文をそのままコピー>",
  "part": ["左大腿四頭筋", "Left quadriceps"],
  "since": "2026-10-21",
  "sinceNt": ["バイエルン戦", "v Bayern Munich"],
  "st": "out",
  "now": ["チーム練習への合流まで、まだ数週間（アルテタ監督・12月1日）", "Still a few weeks from training with the team (Arteta, 1 Dec)"],
  "ret": {"d": "2026-12-27", "k": "report", "t": ["補足（日本語）", "Note (English)"]},
  "src": [{"n": "Daily Cannon", "u": "https://…", "d": "2026-12-10"}]
 }
}
```

| 項目 | 内容 |
|---|---|
| `of` | **必須**。その選手の `inj` の文と1文字も違わない写し。`inj` の文を変えたら `of` も同じにする。違っていると、サイトは `injx` を使わず `inj` の文だけを出す（古い見込みを出さないための安全装置） |
| `part` | **必須**。負傷の部位・種類 `[日本語, English]` |
| `since` | 負傷した日（UK の日付）。分からなければ省く |
| `sinceNt` | いつ・どの試合で負傷したかの短い補足 `[日本語, English]`。省略可 |
| `st` | `out`＝離脱中／`train`＝練習に復帰（まだ出場していない）／`doubt`＝出場微妙。省くと `out` |
| `now` | 今の状況を1文で `[日本語, English]`。誰の発言か・いつの情報かを入れる。省略可 |
| `ret` | 復帰の見込み。`d`＝日付（UK の日付。試合日と同じなら相手の名前が自動で付く）、`k`＝`club`（クラブ・監督が時期を示した）か `report`（報道）、`t`＝補足 `[日本語, English]`（省略可） |
| `src` | 出典 `[{n: 名前, u: https の URL, d: 記事の日付}]`。`ret` を入れるなら、その日付が書いてある記事を必ず入れる |

## 復帰の見込み（ret）の決まり
- **出典に日付か試合が書いてあるときだけ入れる。** 「数週間」「年明けごろ」のような幅しか無いときは `ret` を入れず、その言い方を `now` に書く（サイトでは「未定」と出る）。推測で日付を作らない。
- クラブ公式・監督会見が時期を示したら `k` は `club`。メディアや負傷者トラッカー（Sports Mole・premierinjuries.com など）の予想日は `report`（サイトで「報道ベース」と出る）。
- 公式と報道が食い違うときは公式を優先する。
- 予定日を過ぎても復帰していないときは、新しい出典で入れ直すか、`ret` を消す。

## 確認
- `python3 -c "import json;d=json.load(open('profiles.json'));assert all(d['injx'][k]['of']==d['inj'][k] for k in d.get('injx',{}))"`
- profiles.json は今の形（indent=1・ensure_ascii=False）を保つ。
