#!/usr/bin/env python3
"""新着（incoming.json）の簡易タグ付けの回帰テスト（Playwright）。実行: python3 -m http.server 8766 & python3 tools/test_quicktag.py
別人の名前の一部に当たって違う人物のタグが付く誤り（ルイス＝スケリー → ティム・ルイス／ダビド・ルイス など）を固定する。"""
import sys
from playwright.sync_api import sync_playwright
BASE=sys.argv[1] if len(sys.argv)>1 else 'http://localhost:8766/'
fails=[]
def chk(c,msg):
    print(('OK  ' if c else 'NG  ')+msg)
    if not c: fails.append(msg)
JS="""(t)=>{ const r=mergeIncoming([],META,[{id:'t1',d:'2026-12-03 10:56',t:t}])[0];
  return {p:r.p.map(i=>META.people[i].n), so:r.so.map(i=>META.sen[i])}; }"""
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(); pg.goto(BASE+'#home'); pg.wait_for_function("typeof META!=='undefined'&&META&&META.people")
    q=lambda t: pg.evaluate(JS,t)
    r=q('先発5人を入れ替えたブレントフォード戦で、マイルズ・ルイス＝スケリーがスタメンに入らなかった理由についてジェームズ・マクニコラス記者が考察。試合前会見で最近の同選手の「コントロール」を問われたミケル・アルテタはこう答えていた。（@gunnerblog）')
    chk(set(r['p'])=={'マイルズ・ルイス＝スケリー','ミケル・アルテタ'},'ルイス＝スケリーのポストにティム・ルイス／ダビド・ルイスを付けない: '+str(r['p']))
    chk(r['so']==['James McNicholas'],'文末の（@gunnerblog）からマクニコラス記者を出典に付ける: '+str(r['so']))
    for t in ['ルイス＝スケリーが先発へ','ルイス=スケリーが先発へ','ルイス・スケリーが先発へ','ルイススケリーが先発へ','Lewis-Skelly to start']:
        chk(q(t)['p']==['マイルズ・ルイス＝スケリー'],'表記ゆれでもルイス＝スケリーだけ: '+t+' '+str(q(t)['p']))
    chk(q('ティム・ルイスが退任')['p']==['ティム・ルイス'],'フルネームならティム・ルイス')
    chk(q('ダビド・ルイスが語る')['p']==['ダビド・ルイス'],'フルネームならダビド・ルイス')
    chk(q('PSGのルイス・エンリケ監督が語る')['p']==[],'ルイス・エンリケにルイスを付けない')
    chk(q('フォレストのギブス＝ホワイトに関心')['p']==[],'ギブス＝ホワイトにベン・ホワイトを付けない')
    chk(q('主審はポール・ティアニーに決定')['p']==[],'ポール・ティアニーにキーラン・ティアニーを付けない')
    chk(q('PSGのザイール＝エメリが先発')['p']==[],'ザイール＝エメリにウナイ・エメリを付けない')
    chk(q('ウェストハムのサリバン会長が語る')['p']==[],'サリバンにサリバを付けない')
    chk(q('アーセナルのサポーターが集結')['p']==[],'サポーターに人物を付けない')
    chk('イーサン・ヌワネリ' not in q('エメルソン・ヌワネリが残留へ')['p'],'弟エメルソンに兄イーサン・ヌワネリを付けない: '+str(q('エメルソン・ヌワネリが残留へ')['p']))
    chk(set(q('サリバとライスが先発、ティアニーは欠場')['p'])=={'デクラン・ライス','ウィリアム・サリバ','キーラン・ティアニー'},'姓だけの表記は今までどおり当たる')
    chk(q('マーティン・ウーデゴールが復帰')['p']==['マルティン・ウーデゴール'],'名の表記ゆれ（マーティン／マルティン）は当たる')
    chk(q('アルテタアーセナルの強さ')['p']==['ミケル・アルテタ'],'「アルテタアーセナル」は当たる')
    chk(q('スロット監督が語る')['p']==['アルネ・スロット'],'姓だけの「スロット」はアルネ・スロット')
    chk(q('キャンベルの発掘')['p']==[],'同じ姓が2人いる「キャンベル」は姓だけでは付けない')
    chk(q('冨安健洋サイドと協議')['p']==['冨安健洋'],'漢字の名前は後ろがカタカナでも当たる')
    r=q('【The Sun】（@sr_collings）\nライスが語る')
    chk(r['so']==['The Sun','Simon Collings'],'【媒体】（@記者ID）は今までどおり: '+str(r['so']))
    b.close()
sys.exit(1 if fails else 0)
