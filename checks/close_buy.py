"""「当日+10%以上で高値圏を保った銘柄を引けで買い、翌朝の寄り〜30分で売る」（12/1 ユーザーが共有した X の手法）を測る。
11/14 の BNF プライム版（+7%以上・出来高2倍・高値引け近く→翌日の寄りで売り）は +0.14%（リスクオン+0.19% t2.73）で利幅が小さかった。
今回の違い: +10%以上・後場が崩れていない・高値から押していない、出口が「寄り〜30分の跳ねで5〜10%利確」。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。

足: 5分足（60日、朝の30分=9:30前の足を正確に見る）と60分足（約2年、朝の窓=9:00〜10:00の1本で近似）。日足は場中の足から作る。
入る日の条件（引けで買う）
  上げ   = 前日終値→終値 +10%以上
  出来高 = 前日の2倍以上
  売買代金 = 終値×出来高 5億円以上（実際に買える大きさ）
  形「全部」   = 陽線・終値が高値の97%以上（押していない）・終値が後場寄りの値以上（後場が右肩下がりでない）
  形「押した」 = 終値が高値の95%未満（投稿の「触らない銘柄」）… 比べる用
  形「何でも」 = 上げ・出来高・代金だけ … 比べる用
  材料1日目 = 前日の上げが+5%未満（「全部」にさらに足す）
出口（翌日、往復0.1%込み、%）
  寄り       = 翌日の始値で売る
  朝の終わり = 朝の窓の最後の足の終値で売る（5分足=9:25の足、60分足=9:00の足）
  利確5% / 利確10% = 朝の窓の中で入り値+5%（+10%）に届いたら売る（寄りで超えていれば始値）。届かなければ朝の終わりで売る
  翌日引け   = 翌日の終値（比べる用）
"""

from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

from flag_break import download
from week_flow import COST, OUT, UNIV, prime_codes

TF = {"5分足": ("5m", "60d", 9 * 60 + 30), "60分足": ("60m", "730d", 10 * 60)}


def days_of(b: pd.DataFrame, win_end: int) -> list[dict]:
    b = b.copy()
    b["d"] = b.index.normalize()
    b["m"] = b.index.hour * 60 + b.index.minute
    out = []
    for d, g in b.groupby("d", sort=True):
        pm = g[g["m"] >= 12 * 60 + 30]
        win = g[g["m"] < win_end]
        out.append(dict(d=d, open=g["open"].iloc[0], high=g["high"].max(), low=g["low"].min(), close=g["close"].iloc[-1],
                        vol=g["volume"].sum(), pm_open=pm["open"].iloc[0] if len(pm) else np.nan,
                        win_high=win["high"].max() if len(win) else np.nan,
                        win_close=win["close"].iloc[-1] if len(win) else np.nan))
    return out


def stats(x: pd.Series, d: pd.Series, split) -> dict:
    byday = x.groupby(d).mean()
    n, m = len(byday), byday.mean()
    sd = byday.std(ddof=1) if n > 1 else 0
    t = m / (sd / math.sqrt(n)) if sd and n > 1 else 0
    e, la = byday[byday.index < split].mean(), byday[byday.index >= split].mean()
    ok = e > 0 and la > 0
    judge = "件数不足" if n < 20 else ("◎ 合格候補" if t >= 2 and ok else ("△ 要観察" if t >= 1.5 and ok else "× 優位性なし"))
    r = lambda v: None if (isinstance(v, float) and math.isnan(v)) else round(v, 3)  # noqa: E731
    return dict(回数=len(x), 日数=n, 平均pct=r(x.mean()), 日ごと平均=r(m), 勝率=round((x > 0).mean() * 100),
                最悪=r(x.min()), t値=round(t, 2), 前半=r(e), 後半=r(la), 判定=judge)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="プライム")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    OUT.mkdir(parents=True, exist_ok=True)
    md = [f"## 引け買い→翌朝売り（{a.universe}）\n\n単位は%（往復0.1%込み）。入り=当日の終値。\n"]
    allev = []
    for tf, (iv, per, win_end) in TF.items():
        data = download([f"{c}.T" for c in codes], iv, per)
        rows = []
        for s, b in data.items():
            ds = days_of(b, win_end)
            for k in range(1, len(ds) - 1):
                p, t, nx = ds[k - 1], ds[k], ds[k + 1]
                if not (p["close"] > 0 and p["vol"] > 0):
                    continue
                ret = (t["close"] / p["close"] - 1) * 100
                if ret < 10 or ret > 60 or t["vol"] < 2 * p["vol"] or t["close"] * t["vol"] < 5e8:
                    continue
                pp = ds[k - 2]["close"] if k >= 2 else np.nan
                e = t["close"]
                full = t["close"] > t["open"] and t["close"] >= 0.97 * t["high"] and \
                    (np.isnan(t["pm_open"]) or t["close"] >= t["pm_open"])
                pulled = t["close"] < 0.95 * t["high"]
                day1 = not (pp > 0 and (p["close"] / pp - 1) * 100 >= 5)
                r = dict(tf=tf, code=s.replace(".T", ""), d=t["d"], ret=round(ret, 2), full=full, pulled=pulled, day1=day1,
                         gap=round((nx["open"] / e - 1) * 100, 3))
                r["寄り"] = (nx["open"] / e - 1) * 100 - COST
                wc = nx["win_close"] if not np.isnan(nx["win_close"]) else nx["open"]
                r["朝の終わり"] = (wc / e - 1) * 100 - COST
                for tp in (5, 10):
                    lv = e * (1 + tp / 100)
                    if nx["open"] >= lv:
                        x = nx["open"]
                    elif not np.isnan(nx["win_high"]) and nx["win_high"] >= lv:
                        x = lv
                    else:
                        x = wc
                    r[f"利確{tp}%"] = (x / e - 1) * 100 - COST
                r["翌日引け"] = (nx["close"] / e - 1) * 100 - COST
                rows.append(r)
        ev = pd.DataFrame(rows)
        if ev.empty:
            md.append(f"### {tf}: 合図なし\n")
            continue
        allev.append(ev)
        split = ev["d"].min() + (ev["d"].max() - ev["d"].min()) / 2
        tab = []
        groups = {"全部": ev["full"], "全部＋材料1日目": ev["full"] & ev["day1"], "押した（触らない銘柄）": ev["pulled"],
                  "何でも（+10%・出来高2倍・代金5億）": pd.Series(True, index=ev.index)}
        for g, m in groups.items():
            x = ev[m]
            if x.empty:
                continue
            for col in ("寄り", "朝の終わり", "利確5%", "利確10%", "翌日引け"):
                tab.append(dict(形=g, 出口=col, 窓の平均=round(x["gap"].mean(), 2), **stats(x[col], x["d"], split)))
        md.append(f"### {tf}（{len(data)}銘柄、{ev['d'].min().date()}〜{ev['d'].max().date()}、前後半の境 {split.date()}）\n\n"
                  + pd.DataFrame(tab).to_markdown(index=False) + "\n")
        # 年別（60分足だけ、「全部」の寄りと利確5%）
        if tf == "60分足":
            x = ev[ev["full"]].copy()
            x["年"] = x["d"].dt.year
            y = x.groupby("年").agg(回数=("寄り", "size"), 寄り=("寄り", "mean"), 利確5=("利確5%", "mean"),
                                   朝の終わり=("朝の終わり", "mean")).round(3).reset_index()
            md.append("年別（全部）\n\n" + y.to_markdown(index=False) + "\n")
    if allev:
        pd.concat(allev).to_csv(OUT / "close_buy_events.csv", index=False)
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
