"""三角ができやすい銘柄とそうでない銘柄の違い（12/5 ユーザーの問い）。heavy-check から手動で動かす。

5分足60日・大型108＋AI半導体。三角の判定は strong_side.py と同じ（直近12本の高値・安値に直線、上は下向き・下は上向き・狭まる・最後の幅がその日の5分足1本の値幅の中央値の2倍以上＝銘柄の揺れに合わせる）。
銘柄ごとに: 三角の割合（判定できた位置のうち三角だった割合）、その三角が12本以内に抜けた割合と、抜けた向きに60分でどれだけ進んだか。
並べる性質: 1日の値幅%、5分足1本の動き%、売買代金（億/日）、呼値÷株価（値段の刻みの粗さ）、日経平均との相関（5分ごとの騰落）。
銘柄の性質か偶然かを見るため、前半30日と後半30日で三角の割合の順位がそろうか（順位相関）も出す。
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, OUTS, dl5m, out, table
from strong_side import nikkei5m

W = 12


def tick(p: float) -> float:
    # TOPIX500 の呼値（大型の主な銘柄）
    for lim, t in [(1000, 0.1), (3000, 0.5), (10000, 1), (30000, 5), (100000, 10)]:
        if p <= lim:
            return t
    return 50


def scan(g: pd.DataFrame):
    n = tri = brk = 0
    moves = []
    h, l, c = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy()
    unit = float(np.median((h - l) / c))  # その日の5分足1本の値幅（中央値）。幅の下限は銘柄の揺れに合わせる
    x = np.arange(W)
    k = W
    while k < len(g) - 1:
        su, iu = np.polyfit(x, h[k - W:k], 1)
        sl, il = np.polyfit(x, l[k - W:k], 1)
        up, lo = su * W + iu, sl * W + il
        mid = (up + lo) / 2
        n += 1
        if su <= 0.0002 * mid and sl >= -0.0002 * mid and (up - lo) < 0.7 * (iu - il) and (up - lo) / mid >= 1 * unit:
            tri += 1
            for j in range(k, min(k + 12, len(g))):
                upj, loj = su * (W + j - k) + iu, sl * (W + j - k) + il
                if c[j] > upj or c[j] < loj:
                    brk += 1
                    sgn = 1 if c[j] > upj else -1
                    e = min(j + 12, len(g) - 1)
                    moves.append(sgn * (c[e] / c[j] - 1) * 100)
                    break
            k += 12  # 同じ三角を何度も数えない
            continue
        k += 1
    return n, tri, brk, moves


def main() -> None:
    codes = sorted(set(UNIV["大型108"]) | set(AI8))
    d5 = dl5m(codes)
    nk = nikkei5m()
    nkr = {}
    for d, g in nk.items():
        nkr.update({(d, t): r for t, r in zip(g.t, g.c.pct_change())})
    rows = []
    for code, b in d5.items():
        days = sorted(b.d.unique())
        half = days[len(days) // 2]
        acc = {"前": [0, 0], "後": [0, 0]}
        n_all = tri_all = brk_all = 0
        mv = []
        rng, bar, val = [], [], []
        for d, g in b.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 40:
                continue
            n, tri, brk, moves = scan(g)
            key = "前" if d < half else "後"
            acc[key][0] += n
            acc[key][1] += tri
            n_all += n; tri_all += tri; brk_all += brk; mv += moves
            rng.append((g.h.max() / g.l.min() - 1) * 100)
            bar.append((np.abs(g.c.pct_change()).mean()) * 100)
            val.append((g.c * g.v).sum() / 1e8)
        if n_all == 0:
            continue
        r = b.c.pct_change()
        nr = pd.Series([nkr.get((d, t), np.nan) for d, t in zip(b.d, b.t)])
        ok = r.notna() & nr.notna() & (b.t != "09:00") & (b.t != "12:30")
        corr = float(np.corrcoef(r[ok], nr[ok])[0, 1]) if ok.sum() > 100 else np.nan
        price = float(b.c.median())
        rows.append(dict(code=code, 三角の割合=tri_all / n_all * 100, 前半=acc["前"][1] / max(acc["前"][0], 1) * 100,
                         後半=acc["後"][1] / max(acc["後"][0], 1) * 100, 抜けた割合=brk_all / max(tri_all, 1) * 100,
                         抜けの向きに60分=np.mean(mv) if mv else np.nan, 値幅=np.mean(rng), 足の動き=np.mean(bar),
                         代金億=np.mean(val), 呼値比=tick(price) / price * 100, 日経相関=corr))
    ev = pd.DataFrame(rows)
    rk = ev[["前半", "後半"]].rank()
    out(f"\n## 三角ができやすい銘柄（{len(ev)}銘柄・5分足60日・12本の三角）")
    out(f"三角の割合の平均 {ev.三角の割合.mean():.2f}%（最小 {ev.三角の割合.min():.2f}%・最大 {ev.三角の割合.max():.2f}%）")
    out(f"前半30日と後半30日の順位相関 {rk.corr().iloc[0, 1]:.2f}（1に近いほど銘柄の性質、0なら偶然）")
    cols = ["値幅", "足の動き", "代金億", "呼値比", "日経相関", "抜けた割合", "抜けの向きに60分"]
    sp = ev[["三角の割合"] + cols].rank().corr().loc["三角の割合", cols]
    table("三角の割合と各性質の順位相関（+なら多いほど三角ができやすい）", [{"性質": k, "順位相関": round(v, 2)} for k, v in sp.items()])
    q = pd.qcut(ev.三角の割合.rank(method="first"), 4, labels=["少ない25%", "やや少ない", "やや多い", "多い25%"])
    g = ev.groupby(q, observed=True)[["三角の割合"] + cols].mean().round(3)
    table("三角の割合で4組に分けた平均", [{"組": i, **r} for i, r in g.iterrows()])
    top = ev.sort_values("三角の割合", ascending=False)
    fmt = lambda r: f"{r.code}({r.三角の割合:.2f}%・値幅{r.値幅:.1f}%・{r.代金億:.0f}億)"
    out("\n多い10銘柄: " + ", ".join(fmt(r) for r in top.head(10).itertuples()))
    out("少ない10銘柄: " + ", ".join(fmt(r) for r in top.tail(10).itertuples()))
    sel = ev[(ev.代金億 >= 100) & (ev.値幅 >= 2.0)].sort_values("三角の割合", ascending=False)
    table("代金100億以上・1日の値幅2%以上の銘柄（三角の多い順）", [
        {"code": r.code, "三角%": round(r.三角の割合, 2), "前半%": round(r.前半, 2), "後半%": round(r.後半, 2),
         "値幅%": round(r.値幅, 2), "代金億": round(r.代金億), "日経相関": round(r.日経相関, 2),
         "抜けの向きに60分%": round(r.抜けの向きに60分, 3)} for r in sel.itertuples()])
    m = ev[ev.code == "8801"]
    if not m.empty:
        r = m.iloc[0]
        out(f"三井不動産8801: 三角{r.三角の割合:.2f}%（順位 {int((ev.三角の割合 > r.三角の割合).sum()) + 1}/{len(ev)}）・前半{r.前半:.2f}/後半{r.後半:.2f}・値幅{r.値幅:.2f}%・代金{r.代金億:.0f}億・日経相関{r.日経相関:.2f}・抜けの向きに60分{r.抜けの向きに60分:+.3f}%")
    out("AI半導体8: " + ", ".join(fmt(r) for r in ev[ev.code.isin(AI8)].sort_values("三角の割合", ascending=False).itertuples()))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
