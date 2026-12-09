"""12/10 ヒートマップ（全体の色）で地合いを判定できるか。Yahoo 5分足60日・大型108＋AI半導体8。手数料なし。heavy-check から手動で動かす。
広がり = その時刻に、その日の寄りより上にいる銘柄の割合（大型108）。ヒートマップが赤（上げ）一色か緑一色かを数字にしたもの。
1) 時刻ごとに、広がりが7割以上／3割以下／その間 の日で、その時刻→大引けの動き（大型108平均・AI半導体8平均）を数える
   （広がりの向きに持ったら何%か、同じ向きに続いた割合）。比べるため、AI半導体8の平均の向き（今の地合いの物差し）でも同じ表を出す。
2) 広がりの時系列を CSV でログに出す（手元の1分足の三角と突き合わせる用）。
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, OUTS, dl5m, out, table


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    big = sorted(set(UNIV["大型108"]))
    d5 = dl5m(sorted(set(big) | set(AI8)))
    rows = []
    for code, b in d5.items():
        for d, g in b.groupby("d"):
            if len(g) < 40:
                continue
            o0, cl = g.iloc[0].o, g.iloc[-1].c
            for r in g.itertuples():
                rows.append((code, d, r.t, (r.c / o0 - 1) * 100, (cl / r.c - 1) * 100))
    ev = pd.DataFrame(rows, columns=["code", "d", "t", "mv", "rest"])
    ev["big"] = ev.code.isin(big)
    ev["ai"] = ev.code.isin(AI8)
    bg = ev[ev.big].groupby(["d", "t"]).agg(br=("mv", lambda s: (s > 0).mean()), bmv=("mv", "mean"), brest=("rest", "mean"))
    ai = ev[ev.ai].groupby(["d", "t"]).agg(amv=("mv", "mean"), arest=("rest", "mean"))
    x = bg.join(ai, how="inner").reset_index()
    days = sorted(x.d.unique())
    h = days[len(days) // 2]
    res = []
    for t in ["09:30", "10:00", "10:30", "11:25", "13:00", "14:00"]:
        y = x[x.t == t]
        for nm, s in [("広がり7割以上（赤一色）", y.br >= 0.7), ("広がり3割以下（緑一色）", y.br <= 0.3), ("その間（まだら）", (y.br > 0.3) & (y.br < 0.7)),
                      ("比べる: AI8平均が+0.5%超", y.amv > 0.5), ("比べる: AI8平均が-0.5%未満", y.amv < -0.5)]:
            z = y[s]
            if z.empty:
                continue
            sg = np.where(z.br >= 0.5, 1, -1) if "広がり" in nm or "まだら" in nm else np.sign(z.amv)
            fb, fa = sg * z.brest, sg * z.arest
            res.append({"時刻": t, "日の分け方": nm, "日数": len(z), "大型→引け（その向きに持つ%）": round(fb.mean(), 3),
                        "AI8→引け（その向きに持つ%）": round(fa.mean(), 3), "大型が同じ向きに続いた%": round((fb > 0).mean() * 100),
                        "前半/後半（大型%）": f"{fb[z.d < h].mean():+.2f}/{fb[z.d >= h].mean():+.2f}"})
    table("ヒートマップの色（寄りより上の銘柄の割合）で、その後の向きが当たるか（5分足60日・手数料なし）", res)
    print("===CSV breadth===")
    for r in x.itertuples():
        print(f"BR,{r.d},{r.t},{r.br:.3f},{r.bmv:.3f},{r.amv:.3f}")
    print("===END===")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
