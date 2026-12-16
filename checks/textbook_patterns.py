"""教科書のチャートの形を全部、日足10年で同じふるいにかける（12/17 ユーザーの教科書の画像8枚「全部測りたい」）。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

測る形（画像の順）
  1 移動平均: 13週線と26週線のゴールデンクロス（買い）・デッドクロス（売り）。本の条件「26週線が横ばい」つきも
  2 ローソク足の形: 十字線・陽の丸坊主・陰の丸坊主・長い上ヒゲ・長い下ヒゲ（高値圏/安値圏で分ける）
  3 はらみ線4種: 陰の陽はらみ・陰の陰はらみ（買い）、陽の陽はらみ・陽の陰はらみ（売り）。次の足で確かめる版も
  4 PER・PBR・ROE: 過去の値がこのデータに無いので測らない（J-Quants の財務が使えるようになってから）
  5 横ばいの上抜け（下げのあと長い横ばい→高値を抜ける、出来高の急増つきも）
  6 保ち合い6種: 上昇三角・下降三角・ペナント（上昇/下降）・ウエッジ（上昇型=下げ続ける線の上抜け/下降型）
     形の向きどおりの抜けと、逆向きの抜けの両方を測る（「形で向きが決まるか」を見る）
  7 トレンドライン3種: 上昇トレンドの下値支持線で反発買い・下降トレンドの上値抵抗線で戻り売り・横ばいの上下の線で逆張り
  8 反転・継続パターン: ダブルボトム/トップ・トリプルボトム/トップ・逆三尊/三尊（ヘッド&ショルダー）・
     上昇/下降フラッグ（継続と反転）・カップ&ハンドル・スクイーズ（三角の抜けの向きに乗る）

決め事（毎日その日までの値だけで決める＝先読みなし）
  山と谷: 前後K=5日で一番高い/安い日。5日後にならないと確定しないので、確定したものだけを順に足す（同じ種類が続いたら極端な方を残す）
  入り: 形がそろった日の引けで分かる→翌日の寄りで入る。出: 入った日を1日目として5・10・20日目の引け（移動平均は20・60日）
  損益: 同じ期間の日経ETF(1321)の動きを引いた値（相場全体の上げ下げを除く）、コスト0.1%込み。売りは符号を反対に
  比べる基準: 全部の日に買った/売った場合（今ある銘柄だけ＝生き残りの偏りがあるので、買いは基準より上かで見る）
  t値・前半(〜2021)/後半(2022〜)は同じ日の複数銘柄を1回と数える
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

import week_flow as wf
from week_flow import OUT, UNIV, download, prime_codes, stats

wf.SPLIT = pd.Timestamp("2022-01-01")
COST = 0.1
K = 5
HOLDS = (5, 10, 20)
MA_HOLDS = (20, 60)
FLAT = 0.07  # 線の傾きが1日あたり±0.07%以内なら「水平」


# ---------- 山と谷 ----------
def zigzag_snapshots(h: np.ndarray, l: np.ndarray) -> list[tuple]:
    """各日 t に「t までに確定した山と谷」の最後の7つ (idx, +1=山/-1=谷, 値) を返す"""
    n = len(h)
    hs, ls = pd.Series(h), pd.Series(l)
    mx = hs.rolling(2 * K + 1, center=True).max().to_numpy()
    mn = ls.rolling(2 * K + 1, center=True).min().to_numpy()
    ev = [(i, 1, h[i]) for i in range(n) if h[i] == mx[i]] + [(i, -1, l[i]) for i in range(n) if l[i] == mn[i]]
    ev.sort(key=lambda x: (x[0], x[1]))
    zz: list[tuple] = []
    snaps: list[tuple] = [()] * n
    p = 0
    for t in range(n):
        while p < len(ev) and ev[p][0] <= t - K:
            i, typ, v = ev[p]
            p += 1
            if zz and zz[-1][1] == typ:
                if (typ == 1 and v > zz[-1][2]) or (typ == -1 and v < zz[-1][2]):
                    zz[-1] = (i, typ, v)
                continue
            if zz and zz[-1][0] == i:  # 同じ日に山と谷→後から来た方は無視
                continue
            zz.append((i, typ, v))
        snaps[t] = tuple(zz[-7:])
    return snaps


def line_at(a: tuple, b: tuple, t: int) -> float:
    return a[2] + (b[2] - a[2]) / (b[0] - a[0]) * (t - a[0])


def slope_pct(a: tuple, b: tuple) -> float:
    return (b[2] - a[2]) / (b[0] - a[0]) / ((a[2] + b[2]) / 2) * 100


# ---------- 1銘柄の合図 ----------
def signals(b: pd.DataFrame) -> list[tuple[int, str, int]]:
    """(合図の日の位置, 形の名前, +1買い/-1売り)"""
    o, h, l, c, v = (b[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    n = len(c)
    out: list[tuple[int, str, int]] = []
    add = lambda t, name, side: out.append((t, name, side))  # noqa: E731

    body = np.abs(c - o)
    rng = h - l
    avg_body = pd.Series(body).rolling(20).mean().shift(1).to_numpy()
    atr = pd.Series(rng).rolling(20).mean().shift(1).to_numpy()
    hi60 = pd.Series(h).rolling(60).max().to_numpy()
    lo60 = pd.Series(l).rolling(60).min().to_numpy()
    pos = (c - lo60) / np.where(hi60 > lo60, hi60 - lo60, np.nan)  # 60日の幅の中の位置 0〜1
    top, bot = pos >= 0.8, pos <= 0.2
    vol50 = pd.Series(v).rolling(50).mean().shift(1).to_numpy()
    hi120 = pd.Series(h).rolling(120).max().shift(1).to_numpy()
    lo120 = pd.Series(l).rolling(120).min().shift(1).to_numpy()

    # 2 ローソク足の形
    for t in range(60, n):
        if not (rng[t] > 0 and atr[t] > 0):
            continue
        up_sh, lo_sh = h[t] - max(o[t], c[t]), min(o[t], c[t]) - l[t]
        big = rng[t] >= 1.5 * atr[t]
        if body[t] <= 0.1 * rng[t] and rng[t] >= atr[t]:
            if top[t]:
                add(t, "2 十字線 高値圏→売り", -1)
            if bot[t]:
                add(t, "2 十字線 安値圏→買い", 1)
        if big and body[t] >= 0.9 * rng[t]:
            add(t, "2 陽の丸坊主→買い" if c[t] > o[t] else "2 陰の丸坊主→売り", 1 if c[t] > o[t] else -1)
        if rng[t] >= atr[t] and up_sh >= 0.5 * rng[t] and up_sh >= 2 * body[t] and top[t]:
            add(t, "2 長い上ヒゲ 高値圏→売り", -1)
        if rng[t] >= atr[t] and lo_sh >= 0.5 * rng[t] and lo_sh >= 2 * body[t] and bot[t]:
            add(t, "2 長い下ヒゲ 安値圏→買い", 1)

    # 3 はらみ線
    for t in range(60, n - 1):
        p = t - 1
        if not (avg_body[t] > 0 and body[p] >= 1.5 * avg_body[t]):
            continue
        if not (max(o[t], c[t]) <= max(o[p], c[p]) and min(o[t], c[t]) >= min(o[p], c[p]) and body[t] <= 0.5 * body[p]):
            continue
        pb, tb = c[p] > o[p], c[t] > o[t]
        if not pb:
            name, side = ("3 陰の陽はらみ→買い", 1) if tb else ("3 陰の陰はらみ→買い", 1)
            area = bot[t]
        else:
            name, side = ("3 陽の陽はらみ→売り", -1) if tb else ("3 陽の陰はらみ→売り", -1)
            area = top[t]
        add(t, name, side)
        if area:
            add(t, name.replace("→", "（" + ("安値圏" if side > 0 else "高値圏") + "）→"), side)
        # 次の足で確かめる: 買いは翌日の引けがはらみの日の高値を超えたら、その翌日の寄り
        if (side > 0 and c[t + 1] > h[t]) or (side < 0 and c[t + 1] < l[t]):
            add(t + 1, name.replace("→", "＋次の足で確認→"), side)

    # 5 横ばいの上抜け
    for t in range(250, n):
        if not (c[t] > hi120[t] and c[t - 1] <= hi120[t - 1]):
            continue
        flat = hi120[t] / lo120[t] <= 1.6
        fell = c[t - 250] >= hi120[t] * 1.2  # 横ばいの前は今より2割以上高かった＝下げのあと
        if flat and fell:
            add(t, "5 下げ→横ばい→120日高値の上抜け→買い", 1)
            if vol50[t] > 0 and v[t] >= 2 * vol50[t]:
                add(t, "5 同上＋出来高2倍→買い", 1)
        if flat and vol50[t] > 0 and v[t] >= 2 * vol50[t]:
            add(t, "5 横ばい→120日高値の上抜け＋出来高2倍（前の下げ問わず）→買い", 1)

    snaps = zigzag_snapshots(h, l)
    used: set = set()

    for t in range(130, n):
        zz = snaps[t]
        if len(zz) < 4:
            continue

        # 6 保ち合い（直近の山2つ・谷2つ）と スクイーズ
        last4 = zz[-4:]
        H = [x for x in last4 if x[1] == 1]
        L = [x for x in last4 if x[1] == -1]
        if len(H) == 2 and len(L) == 2 and t - last4[0][0] <= 60 and last4[-1][0] < t:
            su, sl = slope_pct(*H), slope_pct(*L)
            up_t, lo_t = line_at(*H, t), line_at(*L, t)
            up_y, lo_y = line_at(*H, t - 1), line_at(*L, t - 1)
            key = ("tri", last4[0][0])
            if up_t > lo_t and key not in used:
                inside = all(line_at(*L, j) * 0.99 <= c[j] <= line_at(*H, j) * 1.01 for j in range(last4[-1][0] + 1, t))
                brk = 1 if (c[t] > up_t and c[t - 1] <= up_y) else (-1 if (c[t] < lo_t and c[t - 1] >= lo_y) else 0)
                if inside and brk:
                    used.add(key)
                    shape = None
                    if abs(su) <= FLAT and sl > FLAT:
                        shape, book = "上昇三角", 1
                    elif su < -FLAT and abs(sl) <= FLAT:
                        shape, book = "下降三角", -1
                    elif su < -FLAT and sl > FLAT:
                        shape, book = "ペナント（対称の三角）", 0
                    elif su < -FLAT and sl < -FLAT and sl > su:
                        shape, book = "上昇ウエッジ型（下向きにすぼまる）", 1
                    elif su > FLAT and sl > FLAT and sl > su:
                        shape, book = "下降ウエッジ型（上向きにすぼまる）", -1
                    if shape:
                        pole = c[last4[0][0]] / c[max(0, last4[0][0] - 20)] - 1
                        if book == 0:
                            book = 1 if pole >= 0.10 else (-1 if pole <= -0.10 else 0)
                            if book:
                                shape = ("上昇" if book > 0 else "下降") + shape
                        if book:
                            tag = "本どおりの向きに抜け" if brk == book else "本と逆向きに抜け"
                            add(t, f"6 {shape} {tag}→抜けた向き", brk)
                        add(t, f"8 スクイーズ（{shape if book == 0 else '三角・ウエッジ全部'}）→抜けた向き", brk)

        # 7 トレンドライン
        Ls = [x for x in zz if x[1] == -1][-2:]
        Hs = [x for x in zz if x[1] == 1][-2:]
        if len(Ls) == 2 and t - Ls[0][0] <= 120 and Ls[1][0] - Ls[0][0] >= 10:
            ln = line_at(*Ls, t)
            if slope_pct(*Ls) > FLAT and l[t] <= ln * 1.01 and c[t] >= ln and c[t] > o[t] and ("up", Ls[0][0]) not in used:
                used.add(("up", Ls[0][0]))
                add(t, "7 上昇トレンドの下値支持線で反発→買い", 1)
        if len(Hs) == 2 and t - Hs[0][0] <= 120 and Hs[1][0] - Hs[0][0] >= 10:
            ln = line_at(*Hs, t)
            if slope_pct(*Hs) < -FLAT and h[t] >= ln * 0.99 and c[t] <= ln and c[t] < o[t] and ("dn", Hs[0][0]) not in used:
                used.add(("dn", Hs[0][0]))
                add(t, "7 下降トレンドの上値抵抗線で反落→売り", -1)
        if len(Ls) == 2 and len(Hs) == 2 and min(Ls[0][0], Hs[0][0]) >= t - 120:
            top_ln, bot_ln = (Hs[0][2] + Hs[1][2]) / 2, (Ls[0][2] + Ls[1][2]) / 2
            if abs(Hs[1][2] / Hs[0][2] - 1) <= 0.03 and abs(Ls[1][2] / Ls[0][2] - 1) <= 0.03 and top_ln / bot_ln >= 1.06:
                if l[t] <= bot_ln * 1.01 and c[t] > bot_ln and c[t] > o[t] and ("rb", Ls[1][0]) not in used:
                    used.add(("rb", Ls[1][0]))
                    add(t, "7 横ばいの下値支持線で反発→買い", 1)
                if h[t] >= top_ln * 0.99 and c[t] < top_ln and c[t] < o[t] and ("rt", Hs[1][0]) not in used:
                    used.add(("rt", Hs[1][0]))
                    add(t, "7 横ばいの上値抵抗線で反落→売り", -1)

        # 8 ダブル・トリプル・三尊（ネックラインを今日の引けで初めて抜けた日）
        def neck_break(neck_t: float, neck_y: float, side: int, since: int) -> bool:
            if side > 0:
                ok = c[t] > neck_t and c[t - 1] <= neck_y
            else:
                ok = c[t] < neck_t and c[t - 1] >= neck_y
            return ok and t - since <= 25

        def trend_into(first: tuple, side: int) -> bool:
            j = max(0, first[0] - 30)
            return c[j] >= first[2] * 1.10 if side > 0 else c[j] <= first[2] * 0.90

        a = zz[-3:]
        if len(a) == 3:
            for side, typ in ((1, -1), (-1, 1)):
                if a[0][1] == typ and a[2][1] == typ and abs(a[2][2] / a[0][2] - 1) <= 0.03 and a[2][0] - a[0][0] >= 10:
                    neck = a[1][2]
                    key = ("dbl", side, a[0][0])
                    if key not in used and trend_into(a[0], side) and neck_break(neck, neck, side, a[2][0]):
                        used.add(key)
                        add(t, "8 ダブルボトム→買い" if side > 0 else "8 ダブルトップ→売り", side)
        a = zz[-5:]
        if len(a) == 5:
            for side, typ in ((1, -1), (-1, 1)):
                if not (a[0][1] == typ and a[2][1] == typ and a[4][1] == typ):
                    continue
                e1, e2, e3 = a[0][2], a[2][2], a[4][2]
                n1, n2 = a[1], a[3]
                key = ("five", side, a[0][0])
                if key in used or not trend_into(a[0], side):
                    continue
                if max(e1, e2, e3) / min(e1, e2, e3) - 1 <= 0.03:
                    neck = max(n1[2], n2[2]) if side > 0 else min(n1[2], n2[2])
                    if neck_break(neck, neck, side, a[4][0]):
                        used.add(key)
                        add(t, "8 トリプルボトム→買い" if side > 0 else "8 トリプルトップ→売り", side)
                    continue
                head = (e2 < min(e1, e3) * 0.97) if side > 0 else (e2 > max(e1, e3) * 1.03)
                if head and abs(e3 / e1 - 1) <= 0.05:
                    if neck_break(line_at(n1, n2, t), line_at(n1, n2, t - 1), side, a[4][0]):
                        used.add(key)
                        add(t, "8 逆三尊（逆ヘッド&ショルダー）→買い" if side > 0 else "8 三尊（ヘッド&ショルダー）→売り", side)

        # 8 カップ&ハンドル: 山A→15〜35%下げた底→Aの±5%まで戻った山B→Bから3〜12%の押し（取っ手）→Bを上抜け
        Hs3 = [x for x in zz if x[1] == 1]
        if len(Hs3) >= 2:
            A, B = Hs3[-2], Hs3[-1]
            if 30 <= B[0] - A[0] <= 150 and abs(B[2] / A[2] - 1) <= 0.05 and t - B[0] <= 25 and ("cup", A[0]) not in used:
                cup_low = l[A[0]:B[0]].min()
                handle_low = l[B[0] + 1:t].min() if t > B[0] + 1 else np.nan
                if 0.65 <= cup_low / A[2] <= 0.85 and 0.88 <= handle_low / B[2] <= 0.97 and c[t] > B[2] and c[t - 1] <= B[2]:
                    used.add(("cup", A[0]))
                    add(t, "8 カップ&ハンドル→買い", 1)

    # 8 フラッグ（旗竿のあと5〜20日の平行な揺れ→抜け）
    for t in range(60, n):
        for w in (5, 10, 15, 20):
            s = t - w  # 旗の始まり
            if s - 10 < 0:
                continue
            seg_h, seg_l, seg_c = h[s:t], l[s:t], c[s:t]
            pole = c[s] / c[s - 10] - 1
            fall = c[s] / c[max(0, s - 20)] - 1
            box_hi, box_lo = seg_h.max(), seg_l.min()
            slope = np.polyfit(np.arange(w), seg_c, 1)[0] / seg_c.mean() * 100
            if box_hi / box_lo - 1 > 0.10:
                continue
            if pole >= 0.12 and slope < 0 and c[t] > box_hi:
                add(t, "8 上昇フラッグ（上げ→下向きの旗→上抜け）→買い", 1)
                break
            if pole <= -0.12 and slope > 0 and c[t] < box_lo:
                add(t, "8 下降フラッグ（下げ→上向きの旗→下抜け）→売り", -1)
                break
            if fall <= -0.15 and slope > 0 and c[t] > box_hi:
                add(t, "8 上昇フラッグ（反転: 下げ→上向きの旗→上抜け）→買い", 1)
                break
            if fall >= 0.15 and slope < 0 and c[t] < box_lo:
                add(t, "8 下降フラッグ（反転: 上げ→下向きの旗→下抜け）→売り", -1)
                break
    return out


def ma_signals(b: pd.DataFrame) -> list[tuple[int, str, int]]:
    """1 13週線と26週線の交差。週の最後の日の引けで分かる"""
    wk = b["close"].groupby(b.index.to_period("W-FRI")).agg(["last"])
    last_day = b.index.to_series().groupby(b.index.to_period("W-FRI")).max()
    m13, m26 = wk["last"].rolling(13).mean(), wk["last"].rolling(26).mean()
    chg26 = m26 / m26.shift(4) - 1
    pos = {d: i for i, d in enumerate(b.index)}
    out = []
    for k in range(27, len(wk)):
        d = last_day.iloc[k]
        t = pos[d]
        if m13.iloc[k] > m26.iloc[k] and m13.iloc[k - 1] <= m26.iloc[k - 1]:
            out.append((t, "1 ゴールデンクロス（13週×26週）→買い", 1))
            if chg26.iloc[k] >= -0.01:
                out.append((t, "1 ゴールデンクロス＋26週線が横ばい以上→買い", 1))
        if m13.iloc[k] < m26.iloc[k] and m13.iloc[k - 1] >= m26.iloc[k - 1]:
            out.append((t, "1 デッドクロス（13週×26週）→売り", -1))
            if chg26.iloc[k] <= 0.01:
                out.append((t, "1 デッドクロス＋26週線が横ばい以下→売り", -1))
    return out


def regimes(b: pd.DataFrame, bench: pd.DataFrame, vix: pd.DataFrame | None) -> dict[str, np.ndarray]:
    """合図の日（引けで分かる）の局面。地合い=日経ETFが75日線の上か、恐怖=前夜のVIX、RSI=14日の単純平均（アプリと同じ計算）"""
    c = b["close"]
    bcl = bench["close"]
    mkt = (bcl > bcl.rolling(75).mean()).reindex(b.index).ffill()
    mkt = np.where(mkt.to_numpy(dtype=float) == 1, "上げ地合い", "下げ地合い")
    d = c.diff()
    up, dn = d.clip(lower=0).rolling(14).mean(), (-d.clip(upper=0)).rolling(14).mean()
    rsi = (100 * up / (up + dn)).to_numpy()
    rsi_l = np.where(rsi >= 70, "RSI70以上", np.where(rsi <= 30, "RSI30以下", "RSI中間"))
    trend = np.where(c.to_numpy() > c.rolling(75).mean().to_numpy(), "株が75日線の上", "株が75日線の下")
    if vix is not None:
        v = vix["close"]
        prev = v.reindex(v.index.union(b.index)).sort_index().shift(1).ffill().reindex(b.index).to_numpy()  # 同じ日付の米国分は使わない
        fear = np.where(prev >= 25, "恐怖(VIX25以上)", np.where(prev <= 15, "平穏(VIX15以下)", "VIX中間"))
    else:
        fear = np.full(len(b), "VIX不明")
    return dict(mkt=mkt, fear=fear, rsi=rsi_l, trend=trend)


REG: dict[str, np.ndarray] = {}


def outcomes(b: pd.DataFrame, bench: pd.DataFrame, sig: list, holds) -> list[dict]:
    o, c = b["open"].to_numpy(), b["close"].to_numpy()
    bo = bench["open"].reindex(b.index).to_numpy()
    bc = bench["close"].reindex(b.index).to_numpy()
    n = len(c)
    rows = []
    for t, name, side in sig:
        if t + 1 >= n:
            continue
        for hd in holds:
            e = t + hd
            if e >= n or not (bo[t + 1] > 0 and bc[e] > 0):
                continue
            r = (c[e] / o[t + 1] - 1) * 100
            rb = (bc[e] / bo[t + 1] - 1) * 100
            if abs(r) > 80 or abs(rb) > 30:  # Yahoo の値の誤り（桁ずれなど）を除く
                continue
            row = dict(d=b.index[t + 1], name=name, side=side, hold=hd, r=side * (r - rb) - COST, raw=side * r - COST)
            for k2, arr in REG.items():
                row[k2] = arr[t]
            rows.append(row)
    return rows


def baseline(b: pd.DataFrame, bench: pd.DataFrame, holds) -> list[dict]:
    t_all = list(range(130, len(b) - 1, 5))  # 5日おき（重い・重なりすぎを避ける）
    rows = []
    for side, nm in ((1, "基準 全部の日に買い"), (-1, "基準 全部の日に売り")):
        rows += outcomes(b, bench, [(t, nm, side) for t in t_all], holds)
    return rows


CUTS = [("mkt",), ("fear",), ("rsi",), ("trend",), ("mkt", "rsi"), ("fear", "rsi"), ("mkt", "trend")]


def cells(ev: pd.DataFrame, base_ev: pd.DataFrame) -> pd.DataFrame:
    """形×持つ日数×局面ごとの成績。基準との差は「同じ局面の全部の日」と比べる"""
    res = []
    for cut in CUTS:
        bkey = {}
        for (side, hd, *vals), g in base_ev.groupby(["side", "hold", *cut]):
            bkey[(side, hd, *vals)] = g.groupby("d")["r"].mean().mean()
        for (nm, hd, *vals), g in ev.groupby(["name", "hold", *cut]):
            if g["d"].nunique() < 30:
                continue
            st = stats(g["r"], g["d"])
            side = int(g["side"].iloc[0])
            res.append(dict(形=nm, 日数_持つ=hd, 局面="×".join(vals), 日数=st["日数"], 日ごと平均=st["日ごと平均"], 勝率=st["勝率"],
                            t値=st["t値"], 前半=st["前半"], 後半=st["後半"], 判定=st["判定"],
                            基準との差=round(st["日ごと平均"] - bkey.get((side, hd, *vals), 0), 3)))
    return pd.DataFrame(res)


def regime_table(ev: pd.DataFrame, uni: str) -> str:
    holds = ev["hold"].isin([5, 10, 20])
    base_ev = ev[ev["name"].str.startswith("基準") & holds]
    pat = ev[~ev["name"].str.startswith("基準") & holds & ~((ev["name"].str.startswith("1 ")) & (ev["hold"] != 20))]
    tab = cells(pat, base_ev)
    tab.to_csv(OUT / f"textbook_局面_{uni}.csv", index=False, encoding="utf-8-sig")
    # 偶然の物差し: 基準（全部の日）を形と同じ数のでたらめな組に分けて同じ表を作る→偶然で何個◎が出るか
    rng = np.random.default_rng(0)
    names = pat["name"].unique()
    fake = base_ev[base_ev["hold"].isin([5, 10, 20])].copy()
    fake["name"] = rng.choice([f"でたらめ{i}" for i in range(len(names))], len(fake))
    keep = rng.random(len(fake)) < len(pat) / max(len(fake), 1)
    fake = fake[keep]
    flip = rng.choice([1, -1], len(fake))
    fake["r"] = np.where(flip == fake["side"], fake["r"], -fake["r"] - 2 * COST)
    fake["side"] = flip
    ftab = cells(fake, base_ev)
    ok = lambda t: t[(t["判定"] == "◎ 合格候補") & (t["基準との差"] > 0)]  # noqa: E731
    md = f"\n\n## 局面で分けた表 {uni}\n\n"
    pct = lambda t: round(100 * len(ok(t)) / max(len(t), 1), 1)  # noqa: E731
    md += f"マス目の数 {len(tab)}、◎かつ基準(同じ局面の全部の日)より上 {len(ok(tab))}個＝{pct(tab)}%。"
    md += f"でたらめの組で同じことをすると マス目 {len(ftab)}、◎ {len(ok(ftab))}個＝{pct(ftab)}%（＝偶然でもこれくらい出る）。\n\n"
    show = tab[(tab["判定"] != "× 優位性なし") & (tab["基準との差"] > 0)].sort_values("t値", ascending=False)
    ex = tab[tab["形"].str.contains("ダブルトップ") & tab["局面"].str.contains("RSI70")]
    show = pd.concat([show, ex]).drop_duplicates()
    cols = list(show.columns)
    md += "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for _, row in show.fillna("").iterrows():
        md += "| " + " | ".join(str(row[x]) for x in cols) + " |\n"
    return md


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    ap.add_argument("--period", default="10y")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    print(f"対象 {a.universe}: {len(codes)}銘柄")
    data = download(["1321.T", "^VIX"] + [f"{x}.T" for x in codes], a.period)
    bench = data.get("1321.T")
    if bench is None:
        raise SystemExit("1321が取れませんでした")
    rows: list[dict] = []
    for k, x in enumerate(codes):
        b = data.get(f"{x}.T")
        if b is None or len(b) < 300:
            continue
        REG.clear()
        REG.update(regimes(b, bench, data.get("^VIX")))
        rows += outcomes(b, bench, signals(b), HOLDS)
        rows += outcomes(b, bench, ma_signals(b), MA_HOLDS)
        rows += baseline(b, bench, HOLDS + (60,))
        if (k + 1) % 100 == 0:
            print(f"{k + 1}/{len(codes)} 計算")
    ev = pd.DataFrame(rows)
    if ev.empty:
        raise SystemExit("合図が1つもありません")
    base = {}
    for (nm, hd), g in ev[ev["name"].str.startswith("基準")].groupby(["name", "hold"]):
        base[(1 if "買い" in nm else -1, hd)] = g.groupby("d")["r"].mean().mean()
    res = []
    for (nm, hd), g in ev.groupby(["name", "hold"]):
        s = stats(g["r"], g["d"])
        side = int(g["side"].iloc[0])
        s["基準との差"] = round(s.get("日ごと平均", 0) - base.get((side, hd), 0), 3) if not nm.startswith("基準") else None
        s["日経を引かない平均"] = round(g["raw"].mean(), 3)
        res.append(dict(形=nm, 日数_持つ=hd, **s))
    df = pd.DataFrame(res).sort_values(["形", "日数_持つ"])
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"textbook_{a.universe}.csv", index=False, encoding="utf-8-sig")
    ev.to_csv(OUT / f"textbook_{a.universe}_events.csv.gz", index=False, encoding="utf-8")
    md = f"## 教科書の形 対象: {a.universe} {ev['d'].min():%Y-%m-%d}〜{ev['d'].max():%Y-%m-%d}\n\n"
    md += "損益%=日経ETF(1321)を引いた値・コスト0.1%込み・売りは符号反対。前半〜2021/後半2022〜。\n\n"
    cols = list(df.columns)
    md += "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for _, row in df.fillna("").iterrows():
        md += "| " + " | ".join(str(row[x]) for x in cols) + " |\n"
    md += regime_table(ev, a.universe)
    print(md)
    import os
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md)


if __name__ == "__main__":
    main()
