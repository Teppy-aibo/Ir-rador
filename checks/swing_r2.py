"""12/11 スイング1: 大型株の25日線-5%割れ→25日線に戻ったら売る（本の大型株逆張り R2）を、使える型に仕上げる検証。
heavy-check から手動で動かす（universe: 大型108 / プライム=20日平均代金30億以上）。日足10年、往復0.1%込み。
入り: 終値が25日線×0.95（または0.92/0.90）を初めて下回った日の次の寄りで買う。
出口: 終値が25日線以上→次の寄りで売る／最長20日の引け／損切り（終値が買値-8%・-12%を割ったら次の寄り、なし）。
比べる相手: 同じ期間の日経平均（^N225）。
資金の動き: 同時に持つ数の上限（3/5/10）、1件=資金÷上限、同じ日は25日線からの離れが大きい順。日々の時価で年率・最大の下げ・年別。
日経を同額売る版（下げの分を消す）も出す。
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from week_flow import UNIV, download, prime_codes
from weekend_1205 import OUTS, out, st, table

COST = 0.1


def signals(data, nk, th, stop, hold, above100=False):
    rows = []
    nkc = nk.close
    for s, b in data.items():
        if s.startswith("^"):
            continue
        o, h, l, c, v = (b[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
        ma = pd.Series(c).rolling(25).mean().to_numpy()
        m100 = pd.Series(c).rolling(100).mean().to_numpy()
        val = pd.Series(c * v).rolling(20).mean().to_numpy() / 1e8
        idx = b.index
        i = 101
        n = len(b)
        while i < n - 2:
            if c[i] < ma[i] * (1 - th) and c[i - 1] >= ma[i - 1] * (1 - th) and (not above100 or c[i] > m100[i]):
                e = o[i + 1]; j_end = None; ex = None
                for j in range(i + 1, min(n, i + 1 + hold)):
                    if c[j] >= ma[j]:
                        j_end = j + 1 if j + 1 < n else j; ex = o[j_end] if j + 1 < n else c[j]; break
                    if stop and c[j] < e * (1 - stop):
                        j_end = j + 1 if j + 1 < n else j; ex = o[j_end] if j + 1 < n else c[j]; break
                if ex is None:
                    j_end = min(n - 1, i + hold); ex = c[j_end]
                r = (ex / e - 1) * 100 - COST
                d0, d1 = idx[i + 1], idx[j_end]
                nr = (nkc.asof(d1) / nkc.asof(idx[i]) - 1) * 100 if d0 >= nkc.index[0] else np.nan
                rows.append(dict(code=s, d=d0, dx=d1, r=r, ex=r - nr if nr == nr else np.nan, gap=(c[i] / ma[i] - 1) * 100,
                                 val=val[i], days=j_end - i))
                i = j_end
            i += 1
    return pd.DataFrame(rows)


def portfolio(ev, data, nk, cap, hedge=False):
    """同時 cap 件まで。日々の時価（終値）で資産の動き。1件の金額=開始時の資産÷cap（複利にしない）"""
    ev = ev.sort_values(["d", "gap"]).reset_index(drop=True)
    days = nk.index[(nk.index >= ev.d.min()) & (nk.index <= ev.dx.max())]
    held = []  # (code, d, dx)
    take = []
    for _, r in ev.iterrows():
        held = [h for h in held if h[2] > r.d]
        if len(held) < cap:
            held.append((r.code, r.d, r.dx)); take.append(r)
    T = pd.DataFrame(take)
    pnl = pd.Series(0.0, index=days)
    for _, r in T.iterrows():
        b = data[r.code]
        seg = b.close[(b.index >= r.d) & (b.index <= r.dx)]
        if len(seg) < 1:
            continue
        e = b.open.get(r.d, seg.iloc[0])
        path = seg / e - 1
        last = r.r / 100
        path.iloc[-1] = last
        daily = path.diff().fillna(path.iloc[0])
        if hedge:
            ns = nk.close[(nk.index >= r.d) & (nk.index <= r.dx)]
            if len(ns):
                npth = ns / nk.close.asof(r.d - pd.Timedelta(days=1)) - 1
                daily = daily.sub(npth.diff().fillna(npth.iloc[0]).reindex(daily.index).fillna(0), fill_value=0)
        pnl = pnl.add(daily.reindex(pnl.index).fillna(0) / cap, fill_value=0)
    eq = (1 + pnl).cumprod()
    yrs = len(eq) / 245
    cagr = eq.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    dd = (eq / eq.cummax() - 1).min()
    yr = pnl.groupby(pnl.index.year).apply(lambda x: (1 + x).prod() - 1)
    return T, cagr, dd, yr


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--universe", default="大型108"); a = ap.parse_args()
    if a.universe == "プライム":
        codes = prime_codes()
    else:
        codes = UNIV["大型108"]
    data = download([f"{c}.T" for c in codes] + ["^N225"], "10y")
    nk = data.pop("^N225")
    # 分割の飛びを含む銘柄の日を消す（前日比±40%超）
    for s in list(data):
        b = data[s]; ch = b.close.pct_change().abs()
        if (ch > 0.4).any():
            data[s] = b[b.index > ch[ch > 0.4].index.max()]
            if len(data[s]) < 150:
                data.pop(s)
    if a.universe == "プライム":
        data = {s: b for s, b in data.items() if (b.close * b.volume).tail(250).mean() / 1e8 >= 30}
    out(f"対象 {a.universe} {len(data)}銘柄・日足10年 {nk.index[0].date()}〜{nk.index[-1].date()}")
    nkr = (nk.close.iloc[-1] / nk.close.iloc[0]) ** (245 / len(nk)) - 1
    out(f"日経平均の年率 {nkr * 100:+.1f}%、最大の下げ {(nk.close / nk.close.cummax() - 1).min() * 100:.0f}%")
    rows = []
    best = None
    for th in (0.05, 0.08, 0.10):
        for stop in (0, 0.08, 0.12):
            for hold in (10, 20):
                ev = signals(data, nk, th, stop, hold)
                if ev.empty:
                    continue
                nm = f"-{int(th * 100)}% 損切り{int(stop * 100) if stop else 'なし'} 最長{hold}日"
                rows.append(st(nm, ev.r, ev.d, unit="%"))
                rows.append(st(nm + "（日経比）", ev.ex, ev.d, unit="%"))
                if th == 0.05 and stop == 0.12 and hold == 20:
                    best = ev
    table("1回あたり（%・手数料込み）。日経比=同じ期間の日経平均との差", rows)
    ev100 = signals(data, nk, 0.05, 0.12, 20, above100=True)
    table("100日線の上だけ（R2b）", [st("-5%・損切り12・20日・100日線の上", ev100.r, ev100.d, unit="%"), st("同（日経比）", ev100.ex, ev100.d, unit="%")])
    ev = best
    ev["y"] = ev.d.dt.year
    out("年別（-5%・損切り12%・20日、1回の平均%／日経比）: " + ", ".join(f"{y}:{len(g)}回 {g.r.mean():+.2f}/{g.ex.mean():+.2f}" for y, g in ev.groupby("y")))
    per = ev.groupby("d").size()
    out(f"1日に重なる数: 中央{per.median():.0f}・上位1%の日 {per.quantile(.99):.0f}件以上・最多 {per.max()}件（{per.idxmax().date()}）")
    rows = []
    for cap in (3, 5, 10):
        for hedge in (False, True):
            T, cagr, dd, yr = portfolio(ev, data, nk, cap, hedge)
            out(f"同時{cap}件{'・日経を同額売り' if hedge else ''}: {len(T)}回 年率{cagr * 100:+.1f}% 最大の下げ{dd * 100:.1f}% 年別 " +
                ", ".join(f"{y}:{v * 100:+.0f}%" for y, v in yr.items()))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
