"""12/10 案1・案4の試算（Yahoo 5分足60日・AI半導体8と大型108・手数料なし）。heavy-check から手動で動かす。
案1 後場寄り「その銘柄だけの窓」の逆張り: 12:30の始値が11時台の箱の外、同じ向きに0.2%以上窓を開けた銘柄が2割未満
     → 12:35の始値で窓と逆に入る。損切り=12:30の足の高値（売り）/安値（買い）。利確=前引けの値。なければ大引け。
案4 後場寄りの大きい窓が地合いとそろう: 12:30の始値が箱の外・前引けから1%以上・同じ向きの窓の銘柄が5割以上
     → 12:30の始値で窓の向きに入る。損切り=箱の反対側。大引けで手じまい。
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

COST = 0.0  # 12/10 ユーザー「手数料なくしていいから」

from week_flow import UNIV
from weekend_1205 import AI8, OUTS, days_of, dl5m, out, st, table


def trade(bars, side, entry, stop, tgt=None):
    for i in range(len(bars)):
        b = bars.iloc[i]
        if (side > 0 and b.l <= stop) or (side < 0 and b.h >= stop):
            ex = min(b.o, stop) if side > 0 else max(b.o, stop)
            break
        if tgt is not None and ((side > 0 and b.h >= tgt) or (side < 0 and b.l <= tgt)):
            ex = tgt
            break
    else:
        ex = bars.iloc[-1].c
    r1 = abs(entry - stop)
    return side * (ex - entry) / r1 - COST / 100 * entry / r1, side * (ex / entry - 1) * 100 - COST


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    big = sorted(set(UNIV["大型108"]) | set(AI8))
    d5 = dl5m(big)
    rows = []
    for code, b in d5.items():
        for d, g in days_of(b).items():
            box, pm = g[(g.t >= "11:00") & (g.t < "11:30")], g[g.t >= "12:30"]
            if len(box) < 5 or len(pm) < 20 or pm.iloc[0].t != "12:30":
                continue
            hi, lo = box.h.max(), box.l.min()
            amc = g[g.t < "11:30"].iloc[-1].c
            b0 = pm.iloc[0]
            gap = (b0.o / amc - 1) * 100
            s = 1 if b0.o > hi else -1 if b0.o < lo else 0
            rows.append(dict(d=d, code=code, ai=code in AI8, gap=gap, s=s, hi=hi, lo=lo, amc=amc, pm=pm))
    ev = pd.DataFrame(rows)
    sh = ev.assign(u=ev.gap > 0.2, dn=ev.gap < -0.2).groupby("d")[["u", "dn"]].mean()
    ev = ev.join(sh, on="d")
    ev["alg"] = np.where(ev.s > 0, ev.u, np.where(ev.s < 0, ev.dn, np.nan))
    res = []
    for r in ev[ev.s != 0].itertuples():
        pm = r.pm
        b0 = pm.iloc[0]
        x = dict(d=r.d, ai=r.ai, alg=r.alg, gap=r.gap)
        # 案1
        if r.alg < 0.2 and len(pm) > 2:
            side = -r.s
            entry = pm.iloc[1].o
            stop = b0.h if side < 0 else b0.l
            if (entry - stop) * side > 0:
                x["R1"], x["p1"] = trade(pm.iloc[1:], side, entry, stop, r.amc if (r.amc - entry) * side > 0 else None)
        # 案4
        if abs(r.gap) >= 1 and r.alg >= 0.5:
            stop = r.lo if r.s > 0 else r.hi
            x["R4"], x["p4"] = trade(pm, r.s, b0.o, stop)
        res.append(x)
    R = pd.DataFrame(res)
    for uname, u in [("AI半導体8", R[R.ai]), ("大型108＋AI8", R)]:
        a, b = u.dropna(subset=["R1"]), u.dropna(subset=["R4"]) if "R4" in u else u.iloc[:0]
        table(f"{uname}｜案1・案4", [st("案1 その銘柄だけの窓の逆張り（R）", a.R1, a.d), st("案1（%）", a.p1, a.d, "%"),
                                     st("案1 窓が前引けから0.5%以上だけ（R）", a[a.gap.abs() >= 0.5].R1, a[a.gap.abs() >= 0.5].d),
                                     st("案4 大きい窓×地合いそろう（R）", b.R4, b.d), st("案4（%）", b.p4, b.d, "%")])
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
