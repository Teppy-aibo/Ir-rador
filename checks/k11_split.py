"""12/11 型11の見直し: 「前場と後場は分ける」「後場寄り直後は入らない」「地合いの向き」を足して並べる。

AI半導体8銘柄・Yahoo 5分足 直近60日・往復0.1%込み。手じまいは大引け、損切りは箱の反対側。
入り方
  基  11時台の箱、12:30から箱の上下に逆指値（今の紙トレ）
  A   11時台の箱、後場寄りが箱の外に窓なら見送り、それ以外は12:35から逆指値
  B   後場だけの箱（12:30〜13:00の高安）、13:00から逆指値
  B2  後場だけの箱（12:30〜13:30の高安）、13:30から逆指値
向きのふるい
  なし / 前場の8銘柄平均と同じ向きだけ / その銘柄の前場と同じ向きだけ / 後場の箱ができた時点の8銘柄平均（寄りから）と同じ向きだけ
コミットした結果は出さない。ログと Summary に出す。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from weekend_1205 import AI8, OUTS, days_of, dl5m, oco, out, st, table

PAPER_FROM = "20261116"
DONE = ["買い", "売り", "両方"]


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
            box = sp("11:00", "11:30")
            amb = g[g.t < "11:30"]
            if len(box) < 5 or len(amb) < 20 or (g.t >= "12:30").sum() < 20:
                continue
            o0 = g.iloc[0].o
            r = dict(d=d, code=code, am=(amb.iloc[-1].c / o0 - 1) * 100)
            hi, lo = box.h.max(), box.l.min()
            pm = g[g.t >= "12:30"]
            r["s基"], r["R基"] = oco(pm, hi, lo)
            r["gap"] = not (lo < pm.iloc[0].o < hi)
            if r["gap"]:
                r["sA"], r["RA"] = "見送り", np.nan
            else:
                r["sA"], r["RA"] = oco(g[g.t >= "12:35"], hi, lo)
            for k, z in (("B", "13:00"), ("B2", "13:30")):
                pb = sp("12:30", z)
                r[f"s{k}"], r[f"R{k}"] = oco(g[g.t >= z], pb.h.max(), pb.l.min())
                r[f"at{k}"] = (pb.iloc[-1].c / o0 - 1) * 100
            r["at基"] = r["atA"] = (pm.iloc[0].o / o0 - 1) * 100
            rows.append(r)
    ev = pd.DataFrame(rows)
    ev = ev.join(ev.groupby("d").am.mean().rename("am8"), on="d")
    for k in ("基", "A", "B", "B2"):
        ev = ev.join(ev.groupby("d")[f"at{k}"].mean().rename(f"at8{k}"), on="d")
    out(f"銘柄×日 {len(ev)}件。後場寄りが11時台の箱の外に窓: {int(ev.gap.sum())}件")

    sgn = lambda s: np.where(s.isin(["買い"]), 1, np.where(s.isin(["売り"]), -1, 0))  # noqa: E731
    ways = {"基": "基 11時台の箱・12:30から（今）", "A": "A 11時台の箱・窓なら見送り・12:35から",
            "B": "B 後場の箱12:30〜13:00・13:00から", "B2": "B2 後場の箱12:30〜13:30・13:30から"}
    for pname, sub in [("60日全部", ev), (f"紙トレの期間（{PAPER_FROM}以降）", ev[ev.d >= PAPER_FROM])]:
        for k, wname in ways.items():
            x = sub[sub[f"s{k}"].isin(DONE)]
            sd = sgn(x[f"s{k}"])
            R = [st("なし", x[f"R{k}"], x.d),
                 st("前場の8銘柄平均と同じ向き", x[f"R{k}"][sd * np.sign(x.am8) > 0], x.d[sd * np.sign(x.am8) > 0]),
                 st("前場の8銘柄平均と逆向き", x[f"R{k}"][sd * np.sign(x.am8) < 0], x.d[sd * np.sign(x.am8) < 0]),
                 st("その銘柄の前場と同じ向き", x[f"R{k}"][sd * np.sign(x.am) > 0], x.d[sd * np.sign(x.am) > 0]),
                 st("入る前の8銘柄平均と同じ向き", x[f"R{k}"][sd * np.sign(x[f"at8{k}"]) > 0], x.d[sd * np.sign(x[f"at8{k}"]) > 0]),
                 st("買いだけ", x[f"R{k}"][sd > 0], x.d[sd > 0]),
                 st("売りだけ", x[f"R{k}"][sd < 0], x.d[sd < 0])]
            table(f"{pname}｜{wname}", R)
    t = ev[ev.d == ds[-1]]
    out(f"\n最終日 {ds[-1]} の再現: " + "; ".join(
        f"{r.code} 基{r['s基']}{r['R基']:+.2f} A{r['sA']}{r['RA']:+.2f} B{r['sB']}{r['RB']:+.2f} B2{r['sB2']}{r['RB2']:+.2f}"
        for _, r in t.iterrows()) + f"｜前場8銘柄平均{t.am8.iloc[0]:+.2f}%" if len(t) else "")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
