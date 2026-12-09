"""型11（11時台の高安の抜け）の判定の日（12/9）の検証。heavy-check から手動で動かす。

AI半導体8銘柄・Yahoo 5分足 直近60日・往復0.1%込み。12/5 の weekend_1205 の k11 と同じ決め事に、次の入り方を足して並べる。
  基本   12:30から箱の上下に逆指値（今の紙トレと同じ）
  ⑥     5分足の終値で箱の外に出たら、その終値で入る（損切り=箱の反対側に触れたら）
  ⑦     後場寄りから10分は入らない（12:40の足から逆指値。12:40の時点で既に箱の外なら、その足の始値で入る）
  ⑥+⑦  12:40の足から、5分足の終値で入る
それぞれ「本番（3条件）」「見送り側」「全部」「①全部＋前場±1%以内は見送り」「②25本線外し」「②'箱の幅外し」で数える。
期間は 60日全部 と 紙トレの期間（11/16以降）に分ける。結果はログと Summary に出す。コミットはしない。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from weekend_1205 import AI8, COST, OUTS, days_of, dl5m, oco, out, st, stop_trade, table

PAPER_FROM = "20261116"


def close_entry(bars: pd.DataFrame, hi: float, lo: float):
    """5分足の終値が箱の外に出たら、その終値で入る。損切り=箱の反対側（次の足から）、手じまい=大引け"""
    for i in range(len(bars)):
        b = bars.iloc[i]
        if b.c > hi or b.c < lo:
            up = b.c > hi
            side = "買い" if up else "売り"
            entry, stop = b.c, (lo if up else hi)
            ex = stop_trade(bars, side, entry, stop, i + 1)
            r1 = abs(entry - stop)
            R = ((ex - entry) if up else (entry - ex)) / r1 - COST / 100 * entry / r1
            return side, R, b.t
    return "約定なし", np.nan, ""


def oco_t(bars: pd.DataFrame, hi: float, lo: float):
    """oco と同じ計算で、入った足の時刻も返す"""
    side, R = oco(bars, hi, lo)
    t = ""
    if side in ("買い", "売り", "両方"):
        hit = bars[(bars.h >= hi) | (bars.l <= lo)]
        t = hit.iloc[0].t if len(hit) else ""
    return side, R, t


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    d5 = dl5m(AI8)
    ds = sorted({d for b in d5.values() for d in b.d.unique()})
    out(f"5分足 {len(d5)}銘柄・{ds[0]}〜{ds[-1]}・{len(ds)}日")
    rows = []
    for code in AI8:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in days_of(b).items():
            sp = lambda a, z: g[(g.t >= a) & (g.t < z)]  # noqa: E731
            am, box, early = sp("09:00", "10:00"), sp("11:00", "11:30"), sp("09:10", "10:00")
            if len(am) < 10 or len(box) < 5:
                continue
            hi, lo = box.h.max(), box.l.min()
            if hi <= lo:
                continue
            amw = am.h.max() - am.l.min()
            mapct = (box.iloc[-1].c / box.iloc[-1].ma25 - 1) * 100
            vr = box.v.sum() / early.v.sum() if early.v.sum() > 0 else np.nan
            pm, pm40 = g[g.t >= "12:30"], g[g.t >= "12:40"]
            o0 = g.iloc[0].o
            am_c = g[g.t < "11:30"].iloc[-1].c
            r = dict(d=d, code=code, box_ok=hi - lo <= amw * 0.5, ma_ok=abs(mapct) <= 0.7, vol_ok=vr < 0.5,
                     am=(am_c / o0 - 1) * 100, oc=(g.iloc[-1].c / o0 - 1) * 100)
            for k, (s, R, t) in {"基": oco_t(pm, hi, lo), "6": close_entry(pm, hi, lo), "7": oco_t(pm40, hi, lo),
                                 "67": close_entry(pm40, hi, lo)}.items():
                r[f"s{k}"], r[f"R{k}"], r[f"t{k}"] = s, R, t
            rows.append(r)
    ev = pd.DataFrame(rows)
    ev = ev.join(ev.groupby("d").am.mean().rename("am8"), on="d")
    out(f"銘柄×日 {len(ev)}件。本番（3条件）の件数 {int((ev.box_ok & ev.ma_ok & ev.vol_ok).sum())}")

    masks = {"本番（3条件）": lambda x: x.box_ok & x.ma_ok & x.vol_ok,
             "見送り側": lambda x: ~(x.box_ok & x.ma_ok & x.vol_ok),
             "全部（条件なし）": lambda x: x.box_ok | ~x.box_ok,
             "① 全部＋前場8銘柄±1%以内は見送り": lambda x: x.am8.abs() > 1,
             "② 25本線を外す": lambda x: x.box_ok & x.vol_ok,
             "②' 箱の幅を外す": lambda x: x.ma_ok & x.vol_ok}
    ways = {"基": "逆指値12:30〜（今）", "6": "⑥ 5分足の終値で入る", "7": "⑦ 12:40から逆指値", "67": "⑥+⑦ 12:40から終値で入る"}
    for pname, sub in [("60日全部", ev), (f"紙トレの期間（{PAPER_FROM}以降）", ev[ev.d >= PAPER_FROM])]:
        for k, wname in ways.items():
            R = []
            for mname, f in masks.items():
                x = sub[f(sub) & sub[f"s{k}"].isin(["買い", "売り", "両方"])]
                R.append(st(f"{mname}", x[f"R{k}"], x.d))
            table(f"{pname}｜{wname}", R)
        # 1日1R（その日の本番の回数で割る）
        x = sub[masks["本番（3条件）"](sub) & sub["s基"].isin(["買い", "売り", "両方"])]
        dsum = x.groupby("d")["R基"].mean()
        out(f"\n{pname}｜本番を1日1Rに分けた場合: {len(dsum)}日 合計{dsum.sum():+.2f}R、勝ち日{int((dsum > 0).sum())}、"
            f"最大の連続の下げ{(dsum.cumsum() - dsum.cumsum().cummax()).min():.2f}R")
        # 入った時刻（今の入り方）
        y = sub[sub["s基"].isin(["買い", "売り", "両方"])]
        tt = y["t基"].where(y["t基"] < "12:40", "12:40以降")
        g = y.groupby(tt)["R基"].agg(["count", "mean"]).round(3)
        out(f"{pname}｜今の入り方で入った足の時刻（全部）: " + ", ".join(f"{t}:{int(r['count'])}回 平均{r['mean']:+.3f}R" for t, r in g.iterrows()))
    # 紙トレの期間の日ごと（本番・今の入り方）で紙と照らす
    x = ev[(ev.d >= PAPER_FROM) & masks["本番（3条件）"](ev) & ev["s基"].isin(["買い", "売り", "両方"])]
    out("\n紙の期間の本番 日ごと（5分足の再現）: " + ", ".join(f"{d}:{len(g)}回{g['R基'].sum():+.2f}" for d, g in x.groupby("d")))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
