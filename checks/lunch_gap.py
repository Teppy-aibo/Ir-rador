"""後場寄りで11時台の箱（11:00〜11:30の高安）の外に出た時に、その向きに乗る型の条件探し（12/9）。heavy-check から手動で動かす。

12/9 の k11_verdict で、型11の稼ぎの大半が「12:30の足で箱を抜けた分」と分かったので、そこだけを取り出す。
対象: AI半導体8 と 大型108（Yahoo 5分足 直近60日）。往復0.1%込み。
入り方（先に決めた2つ）
  窓入り  12:30の始値が箱の外 → 始値でその向きに入る（昼休みに逆指値を置けば板寄せで約定する値段）
  足入り  12:30の始値は箱の中、12:30の足の中で箱を抜ける → 箱の端で入る（同じ足で反対側にも触れたら-1R）
損切り=箱の反対側、手じまい=大引け（13:00・14:00で降りる場合も%で並べる）。
分ける条件（先に決めたもの）: 窓の大きさ（箱の幅の何倍か・前引けから何%か）、同じ時刻に同じ向きへ窓を開けた銘柄の割合（地合い）、
前場の向きと同じか逆か、箱が狭いか（9時台の値幅の半分以下）。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, COST, OUTS, days_of, dl5m, out, st, stop_trade, table


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    big = sorted(set(UNIV["大型108"]) | set(AI8))
    d5 = dl5m(big)
    ds = sorted({d for b in d5.values() for d in b.d.unique()})
    out(f"5分足 {len(d5)}銘柄・{ds[0]}〜{ds[-1]}・{len(ds)}日")
    rows = []
    for code, b in d5.items():
        for d, g in days_of(b).items():
            am, box, pm = g[(g.t >= "09:00") & (g.t < "10:00")], g[(g.t >= "11:00") & (g.t < "11:30")], g[g.t >= "12:30"]
            if len(am) < 10 or len(box) < 5 or len(pm) < 20 or pm.iloc[0].t != "12:30":
                continue
            hi, lo = box.h.max(), box.l.min()
            if hi <= lo:
                continue
            w = hi - lo
            amc = g[g.t < "11:30"].iloc[-1].c
            o0 = g.iloc[0].o
            b0 = pm.iloc[0]
            gap = (b0.o / amc - 1) * 100
            r = dict(d=d, code=code, ai=code in AI8, gap=gap, amdir=np.sign(amc - o0), narrow=w <= (am.h.max() - am.l.min()) * 0.5,
                     wpct=w / lo * 100, kind="", side=0, R=np.nan, pc=np.nan, p13=np.nan, p14=np.nan, gw=np.nan)
            at = lambda t: pm[pm.t < t].iloc[-1].c if (pm.t < t).any() else pm.iloc[-1].c  # noqa: E731
            if b0.o > hi or b0.o < lo:
                s = 1 if b0.o > hi else -1
                entry, stop = b0.o, (lo if s > 0 else hi)
                r.update(kind="窓入り", side=s, gw=(b0.o - hi) / w if s > 0 else (lo - b0.o) / w)
                ex = stop_trade(pm, "買い" if s > 0 else "売り", entry, stop, 0)
            elif b0.h >= hi or b0.l <= lo:
                if b0.h >= hi and b0.l <= lo:
                    r.update(kind="足入り", side=0, R=-1 - COST / 100 * hi / w)
                    rows.append(r)
                    continue
                s = 1 if b0.h >= hi else -1
                entry, stop = (hi if s > 0 else lo), (lo if s > 0 else hi)
                r.update(kind="足入り", side=s, gw=0.0)
                ex = stop_trade(pm, "買い" if s > 0 else "売り", entry, stop, 1)
            else:
                rows.append(r)
                continue
            r1 = abs(entry - stop)
            r["R"] = s * (ex - entry) / r1 - COST / 100 * entry / r1
            r["pc"] = s * (ex / entry - 1) * 100 - COST
            r["p13"] = s * (at("13:00") / entry - 1) * 100 - COST
            r["p14"] = s * (at("14:00") / entry - 1) * 100 - COST
            rows.append(r)
    ev = pd.DataFrame(rows)
    # 同じ日に、後場寄りで前引けから同じ向きに0.2%以上窓を開けた銘柄の割合（大型108＋AI8全体）
    up = ev.assign(u=ev.gap > 0.2, dn=ev.gap < -0.2).groupby("d")[["u", "dn"]].mean()
    ev = ev.join(up, on="d")
    ev["alg"] = np.where(ev.side > 0, ev.u, np.where(ev.side < 0, ev.dn, np.nan))
    tr = ev[ev.kind != ""]
    out(f"銘柄×日 {len(ev)}件。後場寄りの足で箱の外に出た {len(tr)}件（窓入り {int((tr.kind == '窓入り').sum())}・足入り {int((tr.kind == '足入り').sum())}）")
    for uname, u in [("AI半導体8", tr[tr.ai]), ("大型108＋AI8", tr)]:
        w_, f_ = u[u.kind == "窓入り"], u[u.kind == "足入り"]
        rows_ = [st("全部（R）", u.R, u.d), st("窓入り（R）", w_.R, w_.d), st("足入り（R）", f_.R, f_.d),
                 st("窓入り 大引け（%）", w_.pc, w_.d, "%"), st("窓入り 13:00で降りる（%）", w_.p13, w_.d, "%"),
                 st("窓入り 14:00で降りる（%）", w_.p14, w_.d, "%")]
        for nm, m in [("窓が箱の幅の0.5倍未満", w_.gw < 0.5), ("窓が箱の幅の0.5〜1倍", (w_.gw >= 0.5) & (w_.gw < 1)), ("窓が箱の幅の1倍以上", w_.gw >= 1),
                      ("前引けから0.3%未満の窓", w_.gap.abs() < 0.3), ("前引けから0.3〜1%の窓", (w_.gap.abs() >= 0.3) & (w_.gap.abs() < 1)),
                      ("前引けから1%以上の窓", w_.gap.abs() >= 1),
                      ("同じ向きの窓の銘柄が5割以上（地合い）", w_.alg >= 0.5), ("同じ向きの窓の銘柄が2割未満（その銘柄だけ）", w_.alg < 0.2),
                      ("前場と同じ向き", w_.side == w_.amdir), ("前場と逆の向き", w_.side == -w_.amdir),
                      ("箱が狭い（9時台の半分以下）", w_.narrow), ("箱が広い", ~w_.narrow),
                      ("買い（上の窓）", w_.side > 0), ("売り（下の窓）", w_.side < 0)]:
            x = w_[m]
            rows_.append(st(f"窓入り｜{nm}（R）", x.R, x.d))
        table(f"{uname}｜後場寄りで箱の外に出た時にその向きに乗る（往復0.1%込み）", rows_)
        # 1日にまとめる（その日の窓入りの平均R）
        dd = w_.groupby("d").R.mean()
        out(f"{uname}｜窓入りを1日1Rにまとめた場合: {len(dd)}日 合計{dd.sum():+.2f}R、勝ち日{int((dd > 0).sum())}、"
            f"最大の連続の下げ{(dd.cumsum() - dd.cumsum().cummax()).min():.2f}R")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
