#!/usr/bin/env python3
"""新着ポストを載せるかどうかの判定（自動取得 fetch_x.py 用。毎日の正式タグ付けもこれに従う）。
アーカイブ本体（2022〜）を作ったときの基準（tools/load.py の keep）と同じ考え方:
  載せる: 引用RP / URL・リンクカード付き / 画像・動画付き / 【媒体】見出しや（@媒体）の出典表記つき
          / 載せたポストに自分で続けたスレッドの続き
  載せない: 他人へのリプライ / 上のどれにも当たらない一言・私的な発言 / サイト自体の宣伝（promo.py）
          / 言葉のない引用RP（絵文字だけ＋引用・URL） / tools/skip_ids.txt に載っている ID（手で除外したポスト）"""
import re, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import promo

CITE = re.compile(r'[（(]\s*@\w+|^\s*【[^】]+】')

_SKIP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skip_ids.txt')
WORD = re.compile(r'[0-9A-Za-z０-９Ａ-Ｚａ-ｚぁ-んァ-ヶ一-龠]')

def skip_ids():
    """ニュースとして載せないと決めたポストの ID リスト（1行1件、# 以降はメモ）。感想・応援だけの引用RPなど。"""
    try: return {l.split('#')[0].strip() for l in open(_SKIP, encoding='utf-8')} - {''}
    except FileNotFoundError: return set()

def wordless(text, media=0):
    """絵文字・記号だけで言葉がなく、画像・動画もないポスト（「❤」＋引用RP など）。"""
    return not media and not WORD.search(re.sub(r'https?://\S+', '', text or ''))

def unwanted(text, urls=(), pid=None):
    """取り込み済みでも外すポスト（fetch_x.py が incoming.json から外す）: 宣伝・告知 / skip_ids.txt。
    言葉のないポストはここでは見ない（incoming.json には動画の有無が残らないので、取り込み時の keep() だけで判定する）。"""
    if pid is not None and str(pid) in skip_ids(): return True
    return promo.is_promo(text, urls, pid)

def has_info(text, urls=(), media=0, quoted=False):
    """情報ポストの目印があるか。"""
    return bool(quoted or urls or media or CITE.search((text or '').replace('\u200b', '')))

def keep(text, urls=(), media=0, quoted=False, reply_to=None, me=None, parent_kept=False, pid=None):
    """reply_to: 返信先のユーザーID（返信でなければ None）。parent_kept: 自分への返信（スレッド）の親が載っているか。"""
    if unwanted(text, urls, pid) or wordless(text, media): return False
    if reply_to is not None and reply_to != me: return False      # 他人へのリプライ
    if reply_to is not None and parent_kept: return True           # 載せたポストのスレッドの続き
    return has_info(text, urls, media, quoted)
