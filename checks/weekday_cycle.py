"""「月曜〜火曜に追証・投げ売りが集まり、木曜〜金曜に戻る → 毎週木曜に買い増す」（12/1 ユーザーが思い出した図解）を測る。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）。

使う足: 日足（できるだけ長く）。^N225（1965〜）、1306（TOPIX連動）、1321（日経連動）。
① 曜日ごとの値動き（前日終値→終値、夜の窓=前日終値→始値、場中=始値→終値）。年代ごと。
② 図解の条件: 月曜＋火曜の合計が -2%以下（-4%以下）の週 → 水曜引け／木曜寄りで買って、金曜引け・翌週金曜引けで売る。普段の同じ持ち方と比べる。
③ 積み立て: 毎週の決まった曜日の終値（始値）で同じ金額を買い続けたときの「平均の買い値」。曜日ごとに比べる（低いほど得）。
"""

from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

from flag_break import download

WD = ["月", "火", "水", "木", "金"]


def tstat(x: pd.Series) -> float:
    x = x.dropna()
    if len(x) < 3 or x.std(ddof=1) == 0:
        return 0.0
    return round(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))), 2)


def weekday_table(b: pd.DataFrame) -> pd.DataFrame:
    d = b.copy()
    d["cc"] = d["close"].pct_change() * 100
    d["gap"] = (d["open"] / d["close"].shift() - 1) * 100
    d["oc"] = (d["close"] / d["open"] - 1) * 100
    d["wd"] = d.index.dayofweek
    d["era"] = (d.index.year // 10 * 10).astype(str) + "年代"
    rows = []
    for era, g in [("全期間", d)] + list(d.groupby("era")):
        for w in range(5):
            x = g[g["wd"] == w]
            if len(x) < 5:
                continue
            rows.append(dict(期間=era, 曜日=WD[w], 日数=len(x), 前日比平均=round(x["cc"].mean(), 3), t値=tstat(x["cc"]),
                             上げ率=round((x["cc"] > 0).mean() * 100), 夜の窓=round(x["gap"].mean(), 3),
                             場中=round(x["oc"].mean(), 3)))
    return pd.DataFrame(rows)


def cycle_table(b: pd.DataFrame) -> pd.DataFrame:
    d = b.copy()
    d["wk"] = d.index.to_period("W-SUN")
    d["wd"] = d.index.dayofweek
    weeks = []
    for wk, g in d.groupby("wk"):
        g = g.set_index("wd")
        weeks.append(dict(wk=wk, g=g))
    out = []
    for i in range(1, len(weeks) - 1):
        g, pg, ng = weeks[i]["g"], weeks[i - 1]["g"], weeks[i + 1]["g"]
        if not all(k in g.index for k in (1, 2, 3, 4)) or 4 not in pg.index:
            continue
        base = pg.loc[4, "close"]          # 前の週の金曜の終値
        mt = (g.loc[1, "close"] / base - 1) * 100   # 月曜＋火曜の合計
        wc, to, fc = g.loc[2, "close"], g.loc[3, "open"], g.loc[4, "close"]
        nfc = ng.loc[4, "close"] if 4 in ng.index else np.nan
        out.append(dict(d=weeks[i]["wk"].start_time, mt=mt,
                        水引け買い_金引け=(fc / wc - 1) * 100, 木寄り買い_金引け=(fc / to - 1) * 100,
                        水引け買い_翌週金引け=(nfc / wc - 1) * 100))
    ev = pd.DataFrame(out)
    rows = []
    cols = ["水引け買い_金引け", "木寄り買い_金引け", "水引け買い_翌週金引け"]
    for name, m in [("毎週（普段）", ev["mt"] > -999), ("月火の合計が-2%以下", ev["mt"] <= -2),
                    ("月火の合計が-4%以下", ev["mt"] <= -4), ("月火の合計が+2%以上", ev["mt"] >= 2)]:
        x = ev[m]
        half = ev["d"].min() + (ev["d"].max() - ev["d"].min()) / 2
        for c in cols:
            rows.append(dict(週=name, 持ち方=c, 回数=len(x), 平均pct=round(x[c].mean(), 3), t値=tstat(x[c]),
                             勝率=round((x[c] > 0).mean() * 100) if len(x) else None,
                             前半=round(x[x["d"] < half][c].mean(), 3), 後半=round(x[x["d"] >= half][c].mean(), 3)))
    return pd.DataFrame(rows)


def dca_table(b: pd.DataFrame, years: int) -> pd.DataFrame:
    d = b[b.index >= b.index.max() - pd.DateOffset(years=years)].copy()
    d["wk"] = d.index.to_period("W-SUN")
    d["wd"] = d.index.dayofweek
    rows = []
    for px in ("close", "open"):
        res = {}
        for w in range(5):
            # その曜日が休みの週は、その週の次の営業日（無ければ買わない）
            buys = []
            for _, g in d.groupby("wk"):
                h = g[g["wd"] >= w]
                if len(h):
                    buys.append(h[px].iloc[0])
            buys = np.array(buys)
            res[w] = len(buys) / np.sum(1 / buys)   # 同じ金額で買った平均の買い値（調和平均）
        avg = np.mean(list(res.values()))
        for w in range(5):
            rows.append(dict(期間=f"直近{years}年", 値=("終値" if px == "close" else "始値"), 曜日=WD[w],
                             平均の買い値_5曜日平均との差pct=round((res[w] / avg - 1) * 100, 3)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="指数")
    ap.parse_args()
    data = download(["^N225", "1306.T", "1321.T"], "1d", "max")
    md = ["## 曜日のサイクル（月火に売られ木金に戻る？・木曜の積み立て）\n\n単位は%（手数料なし）。\n"]
    for s, b in data.items():
        md.append(f"### {s}（{b.index.min().date()}〜{b.index.max().date()}、{len(b)}日）\n")
        wt = weekday_table(b)
        md.append("① 曜日ごと\n\n" + wt.to_markdown(index=False) + "\n")
        md.append("② 月火に売られた週の木金\n\n" + cycle_table(b).to_markdown(index=False) + "\n")
        dc = pd.concat([dca_table(b, y) for y in (5, 10, 20)])
        md.append("③ 毎週同じ曜日に積み立てた平均の買い値（5曜日の平均との差、マイナスほど安く買えた）\n\n"
                  + dc.to_markdown(index=False) + "\n")
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
