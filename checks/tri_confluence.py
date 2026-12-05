"""5分足と1分足の三角が重なって抜け、そこに25本線もあり、地合いと同じ向き＝ユーザーが大きく張る形（12/6）。heavy-check から手動で動かす。

12/6 ユーザー:「5分と1分の三角が重なって抜けたとき、そこに25MAもあったら強いので大きく買う/売る（地合いに乗せて）」
「スタートは一番出来高の大きい寄りが多い、太い部分は大事」「地合いと逆行の抜けは利確早め、順行なら欲を出す」。
Yahoo 1分足（約4週）から5分足を作り、三角は tri_pivot.py の山と谷の三角（5分足・1分足それぞれ）。
5分足の三角の抜け1回ごとに印を付けて比べる:
  地合い: 大型の全銘柄平均の「寄り→今」が抜けと同じ向きに±0.3%以上（逆行=反対向きに±0.3%以上）
  25本線: 抜けた5分足の高安の間に5分足25本線がある、か抜けの値段と25本線の差が損切り幅の半分以内
  1分足: 同じ向きの1分足の三角の抜けが、5分足の抜けの10分前〜その足の中にある
  太い足: 三角の起点が、その日それまでで一番出来高の多い5分足
出口: 損切り（反対側の最後の山・谷）/ 30分 / 60分 / 大引け。R=損切り幅、往復0.1%込み。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from three_min import dl1m
from tri_pivot import MULT, scan_day
from week_flow import UNIV
from weekend_1205 import AI8, COST, OUTS, out, st, table


def to5m(b1: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for d, g in b1.groupby(b1.index.date):
        r = g.resample("5min", origin=pd.Timestamp(f"{d} 09:00", tz="Asia/Tokyo"), label="left").agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
        rows.append(r)
    b = pd.concat(rows)
    b["d"] = b.index.strftime("%Y%m%d")
    b["t"] = b.index.strftime("%H:%M")
    b["ma25"] = b.c.rolling(25).mean()
    return b.reset_index(drop=True)


def one_min(b1: pd.DataFrame) -> pd.DataFrame:
    b = b1.copy()
    b["d"] = b.index.strftime("%Y%m%d")
    b["t"] = b.index.strftime("%H:%M")
    return b.reset_index(drop=True)


def thr_of(b: pd.DataFrame) -> np.ndarray:
    return ((b.h - b.l).rolling(60, min_periods=20).median().shift(1) * MULT).to_numpy()


def mins(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = sorted(set(UNIV.get(a.universe, UNIV["大型108"])) | set(AI8))
    b1 = {}
    for n in range(0, len(codes), 40):
        b1.update(dl1m(codes[n:n + 40]))
    b5 = {c: to5m(b) for c, b in b1.items()}
    # 地合い: 全銘柄平均の寄り→今
    mk = []
    for c, b in b5.items():
        o = b.groupby("d").o.transform("first")
        mk.append(pd.Series((b.c / o - 1).to_numpy() * 100, index=pd.MultiIndex.from_arrays([b.d, b.t])))
    mkt = pd.concat(mk, axis=1).mean(axis=1)

    rows = []
    for code, b in b5.items():
        b = b.assign(thr=thr_of(b))
        o1 = one_min(b1[code])
        o1 = o1.assign(thr=thr_of(o1))
        ev1 = {}
        for d, g in o1.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 100 or np.isnan(g.thr.iloc[0]):
                continue
            ev1[d] = [(e["向き"], mins(e["入り"])) for e in scan_day(g, g.thr.to_numpy())]
        for d, g in b.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 40 or np.isnan(g.thr.iloc[0]):
                continue
            h, l, c, v = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy(), g.v.to_numpy()
            for e in scan_day(g, g.thr.to_numpy()):
                j, side, stop, entry = e["j"], e["向き"], e["stop"], e["entry"]
                risk = (entry - stop) * side
                m = mkt.get((d, g.t.iloc[j]), np.nan)
                ma = g.ma25.iloc[j]
                tj = mins(g.t.iloc[j])
                res = dict(code=code, d=d, side=side, m=m,
                           同じ地合い=bool(m * side >= 0.3) if not np.isnan(m) else False,
                           逆行=bool(m * side <= -0.3) if not np.isnan(m) else False,
                           線=bool(not np.isnan(ma) and (l[j] <= ma <= h[j] or abs(entry - ma) <= 0.5 * risk)),
                           一分=any(s == side and tj - 10 <= t1 <= tj + 4 for s, t1 in ev1.get(d, [])),
                           太い=bool(v[e["start"]] >= v[:e["start"] + 1].max()))
                for name, nb in (("30分", 6), ("60分", 12), ("引け", 10 ** 6)):
                    end = min(j + nb, len(g) - 1)
                    ex = c[end]
                    for x in range(j + 1, end + 1):
                        if (side > 0 and l[x] <= stop) or (side < 0 and h[x] >= stop):
                            ex = min(g.o.iloc[x], stop) if side > 0 else max(g.o.iloc[x], stop)
                            break
                    res[name] = ((ex - entry) * side - COST / 100 * entry) / risk
                rows.append(res)
    ev = pd.DataFrame(rows)
    days = sorted(ev.d.unique())
    out(f"## 5分と1分の三角の重なり（{ev.code.nunique()}銘柄・1分足{len(days)}日 {days[0]}〜{days[-1]}）")
    out(f"5分足の三角の抜け {len(ev)}回。地合いと同じ向き {ev.同じ地合い.mean() * 100:.0f}%・逆行 {ev.逆行.mean() * 100:.0f}%・"
        f"25本線あり {ev.線.mean() * 100:.0f}%・1分足の抜けも同時 {ev.一分.mean() * 100:.0f}%・太い足が起点 {ev.太い.mean() * 100:.0f}%")

    def row(name, x):
        r = {"組": name, "回数": len(x), "日数": x.d.nunique()}
        for k in ("30分", "60分", "引け"):
            s = st(name, x[k], x.d)
            r[f"{k}R"] = s.get("平均R")
            r[f"{k} t"] = s.get("t値")
        s = st(name, x["60分"], x.d)
        r["60分 前/後"] = f"{s.get('前半')}/{s.get('後半')}"
        r["60分 勝率%"] = s.get("勝率%")
        return r
    S, L, O, T = ev.同じ地合い, ev.線, ev.一分, ev.太い
    groups = [("全部", ev), ("地合いと同じ向き", ev[S]), ("地合いと逆行", ev[ev.逆行]), ("地合い横ばい", ev[~S & ~ev.逆行]),
              ("同じ向き＋25本線", ev[S & L]), ("同じ向き＋1分足も抜け", ev[S & O]), ("同じ向き＋25本線＋1分足（大きく張る形）", ev[S & L & O]),
              ("同じ向き＋太い足が起点", ev[S & T]), ("4つ全部", ev[S & L & O & T]),
              ("25本線＋1分足（地合い問わず）", ev[L & O]), ("条件なしで1分足も抜け", ev[O]), ("25本線だけ", ev[L])]
    table("5分足の三角の抜けに乗った成績（R、往復0.1%込み）", [row(n, x) for n, x in groups if len(x)])
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
