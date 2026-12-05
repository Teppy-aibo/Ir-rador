"""強く上がり（下がり）続ける日を朝のうちに見分けられるか、その日の入り方と出方（12/6 ユーザーの問い）。heavy-check から手動で動かす。

ユーザー:「強く上がり・下がり続ける日かどうかを見極められれば『RSI過熱で今からは入れません』をもっと取れる。三角も機能しないので、こういう日をどう入ってどう出るか」
5分足60日・大型108＋AI半導体。判断の時刻 E = 9:30 と 10:00（その時刻までの足だけを使う）。
朝の印（その時刻までにわかること）:
  強さ   = 寄り→E の動き ÷ その銘柄の過去20日の1日の値幅（高値÷安値）の平均
  きれいさ = |寄り→E| ÷ 途中の5分足の動きの合計（1に近いほど一方向）
  出来高 = 寄り→E の出来高 ÷ 過去20日の同じ時間の平均
  窓     = 寄り値 ÷ 前日終値
  地合い = 全銘柄平均の寄り→E（同じ向きに±0.5%以上か）
  RSI    = 5分足14本のRSI（買いで70以上・売りで30以下＝過熱）
入る: E の終値で、寄り→E と同じ向き。
出る: ①大引け ②5分足の終値が25本線を反対に割ったら ③①に損切り（寄り→Eの反対側の端）④②＋③。往復0.1%込み、%とR（R=入りから損切りまで）。
「走り続けた日」= E→大引けで同じ向きに、その銘柄の1日の値幅の半分以上進んだ日。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, COST, OUTS, dl5m, out, st, table


def rsi(c: pd.Series, n: int = 14) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def build(d5: dict[str, pd.DataFrame], cut: str) -> pd.DataFrame:
    rows = []
    for code, b in d5.items():
        b = b.copy()
        b["rsi"] = rsi(b.c)
        days = [(d, g.reset_index(drop=True)) for d, g in b.groupby("d")]
        rngs, vols = [], []
        prev_c = None
        for d, g in days:
            pre = g[g.t < cut]
            ok = len(g) >= 40 and len(pre) >= 4 and prev_c is not None and len(rngs) >= 10
            if ok:
                o0, k = g.o.iloc[0], len(pre) - 1
                ce = g.c.iloc[k]
                mv = (ce / o0 - 1) * 100
                side = 1 if mv > 0 else -1
                typ = float(np.mean(rngs[-20:]))
                path = np.abs(np.diff(np.r_[o0, pre.c.to_numpy()])).sum()
                hi, lo = pre.h.max(), pre.l.min()
                stop = lo if side > 0 else hi
                risk = abs(ce - stop)
                rest = g.iloc[k + 1:]
                close = g.c.iloc[-1]
                hold = side * (close / ce - 1) * 100 - COST

                ro, rh, rl, rc, rm = (rest[c_].to_numpy() for c_ in ("o", "h", "l", "c", "ma25"))

                def walk(use_stop: bool, use_ma: bool):
                    for i in range(len(rc)):
                        if use_stop and ((side > 0 and rl[i] <= stop) or (side < 0 and rh[i] >= stop)):
                            return min(ro[i], stop) if side > 0 else max(ro[i], stop)
                        if use_ma and not np.isnan(rm[i]) and side * (rc[i] - rm[i]) < 0:
                            return rc[i]
                    return close
                exs = {"引け": close, "25本線": walk(False, True), "損切り": walk(True, False), "損切り＋25本線": walk(True, True)}
                r = dict(code=code, d=d, side=side, mv=mv, 強さ=abs(mv) / typ, きれいさ=abs(ce - o0) / path if path else 0,
                         出来高=pre.v.sum() / np.mean(vols[-20:]) if vols and np.mean(vols[-20:]) > 0 else np.nan,
                         窓=(o0 / prev_c - 1) * 100 * side, rsi=pre.rsi.iloc[-1], 走った=side * (close / ce - 1) * 100 >= typ / 2,
                         risk_pct=risk / ce * 100)
                for name, ex in exs.items():
                    r[name] = side * (ex / ce - 1) * 100 - COST
                    r[name + "R"] = (side * (ex - ce) - COST / 100 * ce) / risk if risk > 0 else np.nan
                r["過熱"] = (r["rsi"] >= 70) if side > 0 else (r["rsi"] <= 30)
                rows.append(r)
            if len(g) >= 40:
                rngs.append((g.h.max() / g.l.min() - 1) * 100)
                vols.append(g[g.t < cut].v.sum())
            prev_c = g.c.iloc[-1]
    ev = pd.DataFrame(rows)
    m = ev.groupby("d").mv.mean()
    ev["地合い"] = ev.d.map(m) * ev.side
    return ev


def summarize(ev: pd.DataFrame, cut: str) -> None:
    out(f"\n## 判断の時刻 {cut}（{ev.code.nunique()}銘柄・{ev.d.nunique()}日・{len(ev)}回）")
    out(f"走り続けた日の割合（全部）{ev.走った.mean() * 100:.0f}%")

    def row(name, x):
        r = {"組": name, "回数": len(x), "走った%": round(x.走った.mean() * 100)}
        for k in ("引け", "25本線", "損切り＋25本線"):
            s = st(name, x[k], x.d, "%")
            r[f"{k}%"] = s.get("平均%")
            r[f"{k} t"] = s.get("t値")
        s = st(name, x["損切り＋25本線R"], x.d)
        r["損切り＋25本線R"] = s.get("平均R")
        r["前/後(引け%)"] = "{}/{}".format(*[st(name, x["引け"], x.d, "%").get(k) for k in ("前半", "後半")])
        return r
    q = pd.qcut(ev.強さ.rank(method="first"), 5, labels=["弱い20%", "2", "3", "4", "強い20%"])
    table(f"{cut}までの動きの強さ（÷いつもの値幅）で5組。同じ向きに乗る", [
        row(f"{lab}（{ev.強さ[q == lab].min():.2f}〜{ev.強さ[q == lab].max():.2f}）", ev[q == lab]) for lab in q.cat.categories])
    s = ev[q == "強い20%"]
    groups = [("強い20% 全部", s),
              ("＋地合いも同じ向きに0.5%以上", s[s.地合い >= 0.5]), ("＋地合いは逆か横ばい", s[s.地合い < 0.5]),
              ("＋きれい（0.5以上）", s[s.きれいさ >= 0.5]), ("＋汚い（0.5未満）", s[s.きれいさ < 0.5]),
              ("＋出来高いつもの1.5倍以上", s[s.出来高 >= 1.5]), ("＋出来高1.5倍未満", s[s.出来高 < 1.5]),
              ("＋窓も同じ向きに1%以上", s[s.窓 >= 1]), ("＋窓なし・逆", s[s.窓 < 1]),
              ("＋RSI過熱", s[s.過熱]), ("＋RSI過熱でない", s[~s.過熱]),
              ("地合い0.5%以上＋きれい＋出来高1.5倍", s[(s.地合い >= 0.5) & (s.きれいさ >= 0.5) & (s.出来高 >= 1.5)])]
    table(f"{cut} 強い20%をさらに分ける（どの印が「走り続ける日」を当てるか）", [row(n, x) for n, x in groups if len(x)])
    table(f"{cut} 全部の組で、RSI過熱かどうか", [row("過熱", ev[ev.過熱]), row("過熱でない", ev[~ev.過熱])])
    # どの印が走る日を当てるか: 走った日と走らなかった日の印の平均
    cols = ["強さ", "きれいさ", "出来高", "窓", "地合い", "rsi"]
    g = ev.groupby("走った")[cols].median().round(2)
    table(f"{cut} 走り続けた日と、そうでない日の朝の印（中央値）", [{"走った": k, **v} for k, v in g.iterrows()])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = sorted(set(UNIV.get(a.universe, UNIV["大型108"])) | set(AI8))
    d5 = dl5m(codes)
    for cut in ("09:30", "10:00"):
        summarize(build(d5, cut), cut)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
