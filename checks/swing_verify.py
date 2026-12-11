"""12/11 スイングの続き。heavy-check から手動で動かす。
A 反発の型を壊しにいく（^N225 1965〜 と 1306 2002〜、手数料0.1%込み）
   合図: S1=1日-4%以下 / S3=月火-2〜-4%(水曜引け) / S4=20日-12%以下。引けで買い→10日・20日後の引け。
   1) 重ならない回だけ（持っている間の次の合図は数えない）を年代別に、その年代の普段と比べる
   2) 同じ年の普段との差（上げ相場の年に偏っているだけか）
   3) 1日・3日遅れて買っても残るか
   4) 持っている間の一番深い含み損（損切りをどこに置くか）
   5) 合図の時だけ日経を持つ運用（年率・最大の下げ・場にいる割合）vs ずっと持つ
B ゴマタロウ型: 右肩上がり（25日線の上・25日線が上向き）で60日高値の近く、2〜3日のもみ合い（幅4%以内）→もみ合いの高値を終値で抜けた日の引けで買う。
   出口: 終値が5日線を割った日の引け（最長10日）／3日持ち。比べる相手=日経の同じ期間、60日高値の引けで買うだけ。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from week_flow import UNIV, download
from weekend_1205 import OUTS, out, st, table

COST = 0.1


def idx(sym: str, period="max") -> pd.Series:
    import yfinance as yf
    d = yf.download(sym, period=period, interval="1d", progress=False, auto_adjust=False)
    d = d.droplevel(1, axis=1) if isinstance(d.columns, pd.MultiIndex) else d
    c = d["Close"].dropna(); c = c[c > 0]
    c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
    return c[~c.index.duplicated()]


def signals(c: pd.Series) -> dict[str, pd.Series]:
    r1 = (c / c.shift(1) - 1) * 100; r20 = (c / c.shift(20) - 1) * 100
    wk = c.index.to_period("W-FRI"); mt = pd.Series(np.nan, index=c.index)
    g = {k: v for k, v in c.groupby(wk)}; ks = sorted(g)
    for j in range(1, len(ks)):
        cur, prev = g[ks[j]], g[ks[j - 1]]
        tue = cur[cur.index.day_of_week <= 1]; wed = cur[cur.index.day_of_week == 2]
        if len(tue) and len(wed):
            mt[wed.index[0]] = (tue.iloc[-1] / prev.iloc[-1] - 1) * 100
    return {"S1 1日-4%以下": r1 <= -4, "S3 月火-2〜-4%": (mt <= -2) & (mt > -4), "S4 20日-12%以下": r20 <= -12}


def nonoverlap(m: pd.Series, hold: int) -> list[int]:
    pos, last = [], -10**9
    for i in np.flatnonzero(m.values):
        if i >= last + hold:
            pos.append(i); last = i
    return pos


def part_a(c: pd.Series, label: str) -> None:
    out(f"\n## A {label} {c.index[0].date()}〜{c.index[-1].date()} {len(c)}日")
    sig = signals(c); v = c.values; n_ = len(c)
    yr = c.index.year
    for hold in (10, 20):
        fwd = pd.Series(np.r_[v[hold:] / v[:-hold] - 1, [np.nan] * hold] * 100 - COST, index=c.index)
        ybase = fwd.groupby(yr).transform("mean")
        rows = [st(f"普段 {hold}日", fwd.dropna(), fwd.dropna().index, unit="%")]
        for nm, m in sig.items():
            for lag in (0, 1, 3):
                pos = [p + lag for p in nonoverlap(m.fillna(False), hold) if p + lag < n_]
                x = fwd.iloc[pos].dropna()
                rows.append(st(f"{nm} {hold}日 遅れ{lag}日", x, x.index, unit="%"))
                if lag == 0:
                    ex = (x - ybase.reindex(x.index))
                    rows.append(st(f"{nm} {hold}日 同じ年の普段との差", ex, ex.index, unit="%"))
        table(f"A {label} {hold}日（重ならない回だけ）", rows)
        for nm, m in sig.items():
            pos = nonoverlap(m.fillna(False), hold)
            x = fwd.iloc[pos].dropna()
            dec = x.groupby((x.index.year // 10) * 10).agg(["size", "mean"])
            base = fwd.dropna().groupby((fwd.dropna().index.year // 10) * 10).mean()
            out(f"{nm} {hold}日 年代別（回・平均%／普段%）: " + ", ".join(
                f"{k}年代 {int(r['size'])}回 {r['mean']:+.2f}/{base.get(k, np.nan):+.2f}" for k, r in dec.iterrows()))
            # 含み損
            mae = []
            for p in pos:
                if p + hold < n_:
                    mae.append((v[p + 1:p + hold + 1].min() / v[p] - 1) * 100)
            mae = np.array(mae)
            if len(mae):
                out(f"   {nm} {hold}日 持っている間の一番深い含み損: 中央{np.median(mae):+.1f}% 下位10%{np.percentile(mae, 10):+.1f}% 最悪{mae.min():+.1f}%")
    # 5) 運用: どれかの合図で20日持つ（持っている間の新しい合図で延長）
    for hold in (10, 20):
        anym = sig["S1 1日-4%以下"] | sig["S3 月火-2〜-4%"] | sig["S4 20日-12%以下"]
        inpos = np.zeros(n_, bool); end = -1
        for i in range(n_ - 1):
            if anym.iloc[i]:
                end = max(end, i + hold)
            if i + 1 <= end:
                inpos[i + 1] = True  # i の引けで買い → i+1 の日のリターンを持つ
        dr = np.r_[0, v[1:] / v[:-1] - 1]
        entries = np.sum(inpos[1:] & ~inpos[:-1])
        strat = np.where(inpos, dr, 0.0)
        strat[np.r_[False, inpos[1:] & ~inpos[:-1]]] -= COST / 100  # 往復分を入る日に
        for since in (1965, 2000, 2016):
            k = c.index.year >= since
            if k.sum() < 200:
                continue
            def stats(r):
                eq = np.cumprod(1 + r[k]); yrs = k.sum() / 245
                dd = (eq / np.maximum.accumulate(eq) - 1).min() * 100
                return (eq[-1] ** (1 / yrs) - 1) * 100, dd
            a, ad = stats(strat); b, bd = stats(dr)
            out(f"運用 {label} 合図で{hold}日持つ {since}〜: 年率{a:+.1f}% 最大の下げ{ad:.0f}% 場にいる割合{inpos[k].mean() * 100:.0f}% 入った回数{entries}（全期間）／ずっと持つ 年率{b:+.1f}% 最大の下げ{bd:.0f}%")


def part_b() -> None:
    out("\n## B ゴマタロウ型（高値圏の2〜3日もみ合い→抜けで買う）大型108＋AI半導体・日足10年")
    syms = sorted(set(UNIV["大型108"]) | set(UNIV["AI半導体"]))
    data = download([f"{x}.T" for x in syms], "10y")
    nk = idx("^N225", "10y")
    rows = {k: [] for k in ("A5", "A3", "A1", "H5", "H3")}
    days = {k: [] for k in rows}
    rel = {k: [] for k in rows}
    for s_, b in data.items():
        ch = b.close.pct_change().abs()
        if (ch > 0.4).any():
            b = b[b.index > ch[ch > 0.4].index.max()]
        if len(b) < 120:
            continue
        o, h, l, c = (b[x].values for x in ("open", "high", "low", "close"))
        ma5 = pd.Series(c).rolling(5).mean().values
        ma25 = pd.Series(c).rolling(25).mean().values
        hi60 = pd.Series(h).rolling(60).max().shift(1).values
        nkc = nk.reindex(b.index).ffill().values
        n_ = len(c); last = -1
        for t in range(70, n_ - 11):
            up = c[t] > ma25[t] and ma25[t] > ma25[t - 5]
            if not up or t <= last:
                continue
            is60 = c[t] >= hi60[t]
            box = None
            for w in (2, 3):
                bh, bl = h[t - w:t].max(), l[t - w:t].min()
                if (bh - bl) / c[t - 1] <= 0.04 and bh >= 0.97 * hi60[t - w] and c[t] > bh:
                    box = (bh, bl); break
            def rec(key, exit_i):
                r = (c[exit_i] / c[t] - 1) * 100 - COST
                rows[key].append(r); days[key].append(b.index[t])
                rel[key].append(r - ((nkc[exit_i] / nkc[t] - 1) * 100 - 0) if not np.isnan(nkc[exit_i] * nkc[t]) else np.nan)
            if box:
                e = t + 10
                for j in range(t + 1, t + 11):
                    if c[j] < ma5[j]:
                        e = j; break
                rec("A5", e); rec("A3", t + 3); rec("A1", t + 1)
                last = e
            elif is60:
                e = t + 10
                for j in range(t + 1, t + 11):
                    if c[j] < ma5[j]:
                        e = j; break
                rec("H5", e); rec("H3", t + 3)
                last = e
    nm = {"A5": "もみ合い抜け 5日線割れで手じまい(最長10日)", "A3": "もみ合い抜け 3日持つ", "A1": "もみ合い抜け 翌日の引け",
          "H5": "60日高値の引けで買うだけ 5日線割れ", "H3": "60日高値の引けで買うだけ 3日持つ"}
    tb = []
    for k in rows:
        tb.append(st(nm[k], rows[k], days[k], unit="%"))
        tb.append(st(nm[k] + "（日経比）", rel[k], days[k], unit="%"))
    table("B ゴマタロウ型", tb)
    for k in ("A5", "A3"):
        x = pd.Series(rel[k], index=pd.to_datetime(days[k])).dropna()
        y = x.groupby(x.index.year).agg(["size", "mean"])
        out(f"{nm[k]} 日経比・年別: " + ", ".join(f"{i}:{int(r['size'])}回{r['mean']:+.2f}" for i, r in y.iterrows()))


def main() -> None:
    part_a(idx("^N225"), "日経平均")
    part_a(idx("1306.T"), "TOPIX連動ETF(1306)")
    part_b()
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
