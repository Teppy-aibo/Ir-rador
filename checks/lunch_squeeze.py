"""「暴落・急騰の2営業日後の後場寄りに、追証の強制決済で跳ねる／沈む」を60分足（約2年）で測る。
12/1 ユーザー: アドテストの11/30後場寄りの上ヒゲ（追証の買い戻し？）を、暴落の数日後で弱くない日に取れないか。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。

根拠: SBI証券は追証の発生日から2営業日後の12:00までに解消されないと、同日の後場寄付で強制決済。
  暴落の日 C に買いの人の追証 → C+2 の後場寄りで投げ売り（下に沈む）
  急騰の日 R に売りの人の追証 → R+2 の後場寄りで買い戻し（上に跳ねる）
追証のせいなら「2日後」だけ目立ち、1日後・3日後では目立たないはず（ずれの比較で確かめる）。

1日の値（60分足から作る）
  前引け = 12時より前の最後の足の終値、後場寄り = 12:30以降の最初の足の始値
  昼の窓   = 後場寄り ÷ 前引け − 1
  昼の窓(市場差) = 昼の窓 − 1306（TOPIX連動ETF）の昼の窓 … 昼休みの先物・ニュースの分を引く
  後場1本目 = 後場寄りの60分足（12:30〜13:30）。上ヒゲ = 高値÷始値−1、下ヒゲ = 安値÷始値−1、1本目の動き = 終値÷始値−1
  後場の残り = 大引け ÷ 後場1本目の終値 − 1
取引（%、往復コスト0.1%込み）
  昼持ち = 前引けで買い → 後場寄りで売り（向きは条件ごとに決める: 急騰後は買い、暴落後は売り）
  寄り逆 = 後場寄りで逆張り → 後場1本目の終値で手じまい（跳ねたら売り、沈んだら買い）
  残り順 = 後場1本目の終値で「昼の窓と同じ向き」→ 大引け
"""

from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

from flag_break import download
from week_flow import COST, OUT, UNIV, prime_codes


def daily_table(b: pd.DataFrame) -> pd.DataFrame:
    b = b.copy()
    b["d"] = b.index.normalize()
    b["mins"] = b.index.hour * 60 + b.index.minute
    rows = []
    for d, g in b.groupby("d"):
        am, pm = g[g["mins"] < 12 * 60], g[g["mins"] >= 12 * 60 + 30]
        if am.empty or pm.empty:
            continue
        p1 = pm.iloc[0]
        rows.append(dict(d=d, open=am["open"].iloc[0], am_close=am["close"].iloc[-1], pm_open=p1["open"],
                         p1_high=p1["high"], p1_low=p1["low"], p1_close=p1["close"], close=g["close"].iloc[-1]))
    t = pd.DataFrame(rows).set_index("d")
    t["prev"] = t["close"].shift(1)
    t["ret"] = (t["close"] / t["prev"] - 1) * 100
    t["am_chg"] = (t["am_close"] / t["prev"] - 1) * 100
    t["gap"] = (t["pm_open"] / t["am_close"] - 1) * 100
    t["wick_up"] = (t["p1_high"] / t["pm_open"] - 1) * 100
    t["wick_dn"] = (t["p1_low"] / t["pm_open"] - 1) * 100
    t["p1"] = (t["p1_close"] / t["pm_open"] - 1) * 100
    t["rest"] = (t["close"] / t["p1_close"] - 1) * 100
    return t


def stats(x: pd.DataFrame, col: str, split) -> dict:
    byday = x.groupby(level=0)[col].mean()
    n, m = len(byday), byday.mean()
    sd = byday.std(ddof=1) if n > 1 else 0
    t = m / (sd / math.sqrt(n)) if sd and n > 1 else 0
    e, la = byday[byday.index < split].mean(), byday[byday.index >= split].mean()
    ok = (e > 0 and la > 0)
    judge = "件数不足" if n < 20 else ("◎ 合格候補" if t >= 2 and ok else ("△ 要観察" if t >= 1.5 and ok else "× 優位性なし"))
    r = lambda v: None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(v, 3)  # noqa: E731
    return dict(回数=len(x), 日数=n, 平均=r(x[col].mean()), 日ごと平均=r(m), 勝率=round((x[col] > 0).mean() * 100),
                t値=round(t, 2), 前半=r(e), 後半=r(la), 判定=judge)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    OUT.mkdir(parents=True, exist_ok=True)
    data = download([f"{c}.T" for c in codes] + ["1306.T"], "60m", "730d")
    if "1306.T" not in data:
        print("1306 が取れず")
        return
    mk = daily_table(data.pop("1306.T"))[["gap"]].rename(columns={"gap": "mk_gap"})
    allt = []
    for s, b in data.items():
        t = daily_table(b).join(mk, how="left")
        t["gap_ex"] = t["gap"] - t["mk_gap"]
        for k in range(1, 6):
            t[f"ret_lag{k}"] = t["ret"].shift(k)
        t["code"] = s.replace(".T", "")
        allt.append(t.dropna(subset=["prev", "ret_lag5"]))
    ev = pd.concat(allt)
    ev.to_csv(OUT / "lunch_squeeze_days.csv")
    split = ev.index.min() + (ev.index.max() - ev.index.min()) / 2
    span = f"{ev.index.min().date()}〜{ev.index.max().date()}"
    md = [f"## 追証の後場寄り（{a.universe}、{len(data)}銘柄、60分足 {span}、前後半の境 {split.date()}）\n",
          "単位は%。昼の窓(市場差)=昼の窓−1306の昼の窓。上ヒゲ/下ヒゲ/1本目=後場寄りの60分足。\n"]

    # 1) ずれの比較: k日前に大きく動いた日の、今日の後場寄りの形
    desc = []
    for th, name in ((5, "急騰"), (-5, "暴落")):
        for k in range(1, 6):
            c = ev[f"ret_lag{k}"]
            x = ev[c >= th] if th > 0 else ev[c <= th]
            if x.empty:
                continue
            desc.append({"前の日の動き": f"{name}({'+' if th > 0 else ''}{th}%以上)", "何日前": k, "回数": len(x),
                         "昼の窓": round(x["gap"].mean(), 3), "昼の窓(市場差)": round(x["gap_ex"].mean(), 3),
                         "上ヒゲ": round(x["wick_up"].mean(), 3), "下ヒゲ": round(x["wick_dn"].mean(), 3),
                         "1本目": round(x["p1"].mean(), 3), "後場の残り": round(x["rest"].mean(), 3)})
    base = ev
    desc.append({"前の日の動き": "全部の日", "何日前": "-", "回数": len(base), "昼の窓": round(base["gap"].mean(), 3),
                 "昼の窓(市場差)": round(base["gap_ex"].mean(), 3), "上ヒゲ": round(base["wick_up"].mean(), 3),
                 "下ヒゲ": round(base["wick_dn"].mean(), 3), "1本目": round(base["p1"].mean(), 3),
                 "後場の残り": round(base["rest"].mean(), 3)})
    md.append("### 1. ずれの比較（追証なら2日前だけ目立つはず）\n\n" + pd.DataFrame(desc).to_markdown(index=False) + "\n")

    # 2) 取引にしたら（往復0.1%込み）
    tab = []
    flat = ev["am_chg"].between(-0.5, 1.5)
    crash_recent = ev[[f"ret_lag{k}" for k in range(2, 6)]].min(axis=1) <= -5
    conds = {
        "急騰の2日後（売りの追証→跳ねる）": (ev["ret_lag2"] >= 5, +1),
        "暴落の2日後（買いの追証→沈む）": (ev["ret_lag2"] <= -5, -1),
        "ユーザー条件: 2〜5日前に暴落×今日の前場-0.5〜+1.5%": (crash_recent & flat, +1),
        "ユーザー条件＋2〜5日前の間に急騰(+5%)もあり": (crash_recent & flat & (ev[[f"ret_lag{k}" for k in range(1, 4)]].max(axis=1) >= 5), +1),
        "比べ: 前場-0.5〜+1.5%の全部の日": (flat, +1),
    }
    for name, (m, sg) in conds.items():
        x = ev[m].copy()
        if x.empty:
            continue
        x["昼持ち"] = sg * x["gap"] - COST
        x["昼持ち(市場差)"] = sg * x["gap_ex"] - COST
        x["寄り逆"] = -np.sign(x["gap"]).replace(0, sg) * x["p1"] - COST
        x["残り順"] = np.sign(x["gap"]).replace(0, sg) * x["rest"] - COST
        for col in ("昼持ち", "昼持ち(市場差)", "寄り逆", "残り順"):
            tab.append(dict(条件=name, 向き="買い" if sg > 0 else "売り", 取引=col, **stats(x, col, split)))
    md.append("### 2. 取引にしたら（%、往復0.1%込み、日ごとに平均してt値）\n\n" + pd.DataFrame(tab).to_markdown(index=False) + "\n")

    # 3) ユーザー条件に当たった日の一覧（新しい順に30件）
    x = ev[crash_recent & flat].sort_index(ascending=False).head(30)
    cols = ["code", "am_chg", "gap", "gap_ex", "wick_up", "wick_dn", "p1", "rest", "ret"]
    md.append("### 3. ユーザー条件に当たった日（新しい順30件）\n\n" + x[cols].round(2).reset_index().to_markdown(index=False) + "\n")
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
