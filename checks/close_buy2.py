"""引け買い→翌朝の寄りで売る版に、上乗せの条件を足して測る（12/29 ユーザー「寄りの上げを取りに行く手法も期待値高そうなものがありそう」）。
入る日の条件は close_buy.py と同じ「何でも」= 前日比+10〜60%・出来高が前日の2倍以上・売買代金5億円以上。入り=当日の終値、出口=翌日の始値（往復0.1%込み）。
足すもの
  ① 高値引け: 終値が高値の99%以上（比べる用に 97%以上・陽線も）
  ② 引け前の出来高: 最後の60分足（14:30〜、無い日は14:00〜）の出来高が1日の何%か → 3等分して比べる
期間: 日足（約10年）で「2年より前・1〜2年前・直近1年」。②は60分足（約2年）なので「1〜2年前・直近1年」。
注意: 今のプライム一覧で取るので、上場廃止の銘柄は抜けている（生き残りの偏り）。
"""

from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

from flag_break import download
from week_flow import COST, OUT, UNIV, prime_codes

END = pd.Timestamp("2026-12-29")
P1, P2 = END - pd.DateOffset(years=2), END - pd.DateOffset(years=1)


LIM = [(100, 30), (200, 50), (500, 80), (700, 100), (1000, 150), (1500, 300), (2000, 400), (3000, 500), (5000, 700),
       (7000, 1000), (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000), (50000, 7000), (70000, 10000),
       (100000, 15000), (150000, 30000), (200000, 40000), (300000, 50000), (500000, 70000), (700000, 100000),
       (1000000, 150000)]


def limit_up(prev, close):
    """前日終値から値幅制限を出し、終値がストップ高（の1%以内）か。引けで買えない（比例配分）ので外して測る。"""
    w = next((w for p, w in LIM if prev < p), 300000)
    return close >= prev + w * 0.99


def period(d):
    return "直近1年" if d >= P2 else ("1〜2年前" if d >= P1 else "2年より前")


def st(x: pd.Series, d: pd.Series) -> dict:
    if len(x) == 0:
        return dict(回数=0)
    by = x.groupby(d).mean()
    n, m = len(by), by.mean()
    sd = by.std(ddof=1) if n > 1 else 0
    t = m / (sd / math.sqrt(n)) if sd and n > 1 else 0
    return dict(回数=len(x), 日数=n, 平均=round(x.mean(), 3), 日ごと平均=round(m, 3), 勝率=round((x > 0).mean() * 100),
                最悪=round(x.min(), 2), t値=round(t, 2))


def events_daily(data):
    rows = []
    for s, b in data.items():
        o, h, c, v = b["open"].to_numpy(), b["high"].to_numpy(), b["close"].to_numpy(), b["volume"].to_numpy()
        idx = b.index
        for k in range(1, len(b) - 1):
            if c[k - 1] <= 0 or v[k - 1] <= 0:
                continue
            ret = (c[k] / c[k - 1] - 1) * 100
            if ret < 10 or ret > 60 or v[k] < 2 * v[k - 1] or c[k] * v[k] < 5e8:
                continue
            rows.append(dict(code=s[:-2], d=idx[k], ret=ret, pos=c[k] / h[k], yang=c[k] > o[k], su=limit_up(c[k - 1], c[k]),
                             寄り=(o[k + 1] / c[k] - 1) * 100 - COST))
    return pd.DataFrame(rows)


def events_60m(data):
    rows = []
    for s, b in data.items():
        b = b.copy()
        b["d"] = b.index.normalize()
        b["m"] = b.index.hour * 60 + b.index.minute
        days = []
        for d, g in b.groupby("d", sort=True):
            late = g[g["m"] >= 14 * 60 + 30]
            if late.empty:
                late = g[g["m"] >= 14 * 60]
            vol = g["volume"].sum()
            days.append(dict(d=d, open=g["open"].iloc[0], high=g["high"].max(), close=g["close"].iloc[-1], vol=vol,
                             late=late["volume"].sum() / vol if vol > 0 else np.nan))
        for k in range(1, len(days) - 1):
            p, t, nx = days[k - 1], days[k], days[k + 1]
            if p["close"] <= 0 or p["vol"] <= 0:
                continue
            ret = (t["close"] / p["close"] - 1) * 100
            if ret < 10 or ret > 60 or t["vol"] < 2 * p["vol"] or t["close"] * t["vol"] < 5e8:
                continue
            rows.append(dict(code=s[:-2], d=t["d"], ret=ret, pos=t["close"] / t["high"], late=t["late"], su=limit_up(p["close"], t["close"]),
                             寄り=(nx["open"] / t["close"] - 1) * 100 - COST))
    return pd.DataFrame(rows)


def table(ev, groups, periods):
    out = []
    for g, m in groups.items():
        x = ev[m]
        row = dict(条件=g, **st(x["寄り"], x["d"]))
        for p in periods:
            y = x[x["per"] == p]
            row[p] = round(y["寄り"].mean(), 3) if len(y) else None
            row[p + "件"] = len(y)
        out.append(row)
    return pd.DataFrame(out).to_markdown(index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="プライム")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    OUT.mkdir(parents=True, exist_ok=True)
    md = [f"## 引け買い→翌朝の寄りで売る・上乗せ条件（{a.universe}）\n単位は%（往復0.1%込み）。t値は日ごとの平均で計算。\n"]

    dd = download([f"{c}.T" for c in codes], "1d", "10y")
    ev = events_daily(dd)
    if not ev.empty:
        ev["per"] = ev["d"].map(period)
        ev.to_csv(OUT / "close_buy2_daily.csv", index=False)
        all_ = pd.Series(True, index=ev.index)
        g = {"基準（+10%・出来高2倍・代金5億）": all_,
             "陽線・終値≥高値97%（前の「全部」に近い）": ev["yang"] & (ev["pos"] >= 0.97),
             "①高値引け 終値≥高値99%": ev["pos"] >= 0.99,
             "①高値引け 終値≥高値99.5%": ev["pos"] >= 0.995,
             "S高引け（引けで買えない）": ev["su"],
             "S高を除く 基準": ~ev["su"],
             "S高を除く ①高値引け99%": ~ev["su"] & (ev["pos"] >= 0.99),
             "S高を除く ①高値引け99.5%": ~ev["su"] & (ev["pos"] >= 0.995),
             "比べる: 終値<高値97%": ev["pos"] < 0.97,
             "比べる: 終値<高値93%（押した）": ev["pos"] < 0.93}
        md.append(f"### 日足（{len(dd)}銘柄、{ev['d'].min().date()}〜{ev['d'].max().date()}）\n\n"
                  + table(ev, g, ["2年より前", "1〜2年前", "直近1年"]) + "\n")
        ev["年"] = ev["d"].dt.year
        y = ev.groupby("年").apply(lambda z: pd.Series(dict(回数=len(z), 基準=z["寄り"].mean(),
                                                         高値引け99=z.loc[z["pos"] >= 0.99, "寄り"].mean(),
                                                         高値引け件=(z["pos"] >= 0.99).sum()))).round(3).reset_index()
        md.append("年別（日足）\n\n" + y.to_markdown(index=False) + "\n")

    hd = download([f"{c}.T" for c in codes], "60m", "730d")
    eh = events_60m(hd)
    if not eh.empty:
        eh["per"] = eh["d"].map(period)
        eh.to_csv(OUT / "close_buy2_60m.csv", index=False)
        md.append(f"60分足のS高引け {int(eh['su'].sum())}件を除いて測る（引けで買えないため）\n")
        eh = eh[~eh["su"]].copy()
        q1, q2 = eh["late"].quantile([1 / 3, 2 / 3])
        g = {"基準": pd.Series(True, index=eh.index),
             f"②引け前の出来高 少ない（<{q1:.0%}）": eh["late"] < q1,
             f"②引け前の出来高 中（{q1:.0%}〜{q2:.0%}）": (eh["late"] >= q1) & (eh["late"] < q2),
             f"②引け前の出来高 多い（≥{q2:.0%}）": eh["late"] >= q2,
             "①高値引け99%": eh["pos"] >= 0.99,
             "①高値引け99%×②多い": (eh["pos"] >= 0.99) & (eh["late"] >= q2),
             "①高値引け99%×②少ない": (eh["pos"] >= 0.99) & (eh["late"] < q1)}
        md.append(f"### 60分足（{len(hd)}銘柄、{eh['d'].min().date()}〜{eh['d'].max().date()}）"
                  f" 引け前の出来高の割合 中央値 {eh['late'].median():.0%}\n\n"
                  + table(eh, g, ["2年より前", "1〜2年前", "直近1年"]) + "\n")
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
