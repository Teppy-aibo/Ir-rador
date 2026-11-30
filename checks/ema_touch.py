"""「EMA20を確定足で抜けた後、EMA20にタッチしたら順張り」（12/1 ユーザーが共有した X の手法、元はゴールドの15分足）を測る。
11/12 に5分足EMA60で近い形を試して×（E015/E016、出口は0.5%/1%固定）。今回は投稿どおりの出口（直近の高値・安値）と本物の15分足で測り直す。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。

買い（売りは値動きを上下反対にして同じ）
  ① 終値が EMA20 を下から上に抜けて確定（前の足の終値は EMA の下）
  ② その後、終値が EMA の上にある間に、足の安値が EMA（1本前の足で決まった値）に触れたら、その値で買い（窓で下に寄ったら始値）
     比べる形: 「1回目のタッチだけ」と「毎回のタッチ」
  利確 = 直近の山（前後2本より高い足の高値、確定済み）のうち入りより上で一番新しいもの − 0.05%
  損切り = 直近の谷（同じく安値）のうち入りより下で一番新しいもの − 0.05%
  時間切れ: 5分足・15分足 = その日の大引け、60分足 = 12本後の終値。夜をまたぐ入りはしない（5分・15分）。
  損益は R（損切り幅=1R）と %（往復0.1%込み）。損切り幅が0.15%未満・5%超、利確が入りより下の回は数えない。
  1銘柄は同時に1回だけ。日ごとに平均して t値、前半／後半＝期間の真ん中で分ける。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from flag_break import TF, download, stats
from week_flow import COST, OUT, UNIV, prime_codes

K = 2
TICK = 0.0005


def ema(c, n=20):
    return pd.Series(c).ewm(span=n, adjust=False).mean().to_numpy()


def scan(o, h, l, c, day, intraday, hold_n, first_only):
    n = len(c)
    e = ema(c)
    last_bar_of_day = np.r_[day[1:] != day[:-1], True]
    is_ph = np.zeros(n, bool)
    is_pl = np.zeros(n, bool)
    for j in range(K, n - K):
        w = slice(j - K, j + K + 1)
        is_ph[j] = h[j] == h[w].max()
        is_pl[j] = l[j] == l[w].min()
    rows = []
    state = False   # 抜けた後で、終値が EMA の上にいる
    touched = False
    i = 30
    while i < n:
        if c[i - 1] > e[i - 1] and c[i - 2] <= e[i - 2]:
            state, touched = True, False
        elif c[i - 1] <= e[i - 1]:
            state = False
        lvl = e[i - 1]
        if not (state and l[i] <= lvl and (not first_only or not touched)):
            i += 1
            continue
        touched = True
        if intraday and (i == 0 or day[i] != day[i - 1]):
            i += 1
            continue   # 寄りの足（夜をまたいだ直後）は数えない
        entry = min(o[i], lvl)
        # 確定済みの山・谷だけ（i-K より前）
        phs = [j for j in range(max(0, i - 200), i - K) if is_ph[j] and h[j] * (1 - TICK) > entry]
        pls = [j for j in range(max(0, i - 200), i - K) if is_pl[j] and l[j] * (1 - TICK) < entry]
        if not phs or not pls:
            i += 1
            continue
        tgt = h[phs[-1]] * (1 - TICK)
        stop = l[pls[-1]] * (1 - TICK)
        risk = (entry - stop) / abs(entry) * 100
        if not (0.15 <= risk <= 5):
            i += 1
            continue
        x, t = None, i
        # 入った足: 安値が損切りに触れていれば損切り（同じ足の中の順番は悪い方に取る）
        while t < n:
            if l[t] <= stop:
                x = min(o[t], stop) if t > i else stop
                break
            if h[t] >= tgt and t > i:
                x = max(o[t], tgt)
                break
            if t == i and c[t] >= tgt:
                x = tgt
                break
            if intraday and last_bar_of_day[t]:
                x = c[t]
                break
            if not intraday and t - i + 1 >= hold_n:
                x = c[t]
                break
            t += 1
        if x is None:
            x, t = c[n - 1], n - 1
        pct = (x - entry) / abs(entry) * 100 - COST
        rows.append(dict(i=i, risk=round(risk, 3), rr=round((tgt - entry) / (entry - stop), 2),
                         pct=round(pct, 3), R=round(pct / risk, 3)))
        state = bool(np.all(c[i:t + 1] > e[i:t + 1]))
        i = t + 1  # 持っている間ずっと EMA の上なら、次のタッチも数える（毎回の形）
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    OUT.mkdir(parents=True, exist_ok=True)
    md = [f"## EMA20 タッチの順張り（{a.universe}）\n\n利確=直近の山、損切り=直近の谷（投稿どおり）。損益は R（損切り幅=1R、往復0.1%込み）。\n"]
    allrows = []
    for tf, (iv, per, _W, intraday, hold_n) in TF.items():
        data = download([f"{c}.T" for c in codes], iv, per)
        if not data:
            md.append(f"### {tf}: データが取れず\n")
            continue
        span = (min(b.index.min() for b in data.values()), max(b.index.max() for b in data.values()))
        for s, b in data.items():
            day = b.index.normalize().to_numpy()
            for side in ("買い", "売り"):
                if side == "買い":
                    o, h, l, c = (b[k].to_numpy(float) for k in ("open", "high", "low", "close"))
                else:
                    o, h, l, c = (-b["open"].to_numpy(float), -b["low"].to_numpy(float),
                                  -b["high"].to_numpy(float), -b["close"].to_numpy(float))
                for variant, fo in (("1回目のタッチ", True), ("毎回のタッチ", False)):
                    for r in scan(o, h, l, c, day, intraday, hold_n, fo):
                        r.update(tf=tf, code=s.replace(".T", ""), side=side, variant=variant, t=b.index[r.pop("i")])
                        r["d"] = r["t"].normalize()
                        allrows.append(r)
        ev = pd.DataFrame([r for r in allrows if r["tf"] == tf])
        if ev.empty:
            md.append(f"### {tf}: 合図なし\n")
            continue
        split = ev["d"].min() + (ev["d"].max() - ev["d"].min()) / 2
        tab = []
        for side in ("買い", "売り"):
            for variant in ("1回目のタッチ", "毎回のタッチ"):
                x = ev[(ev["side"] == side) & (ev["variant"] == variant)]
                if x.empty:
                    continue
                st = stats(x, "R", split)
                tab.append(dict(向き=side, 形=variant, 損切り幅平均pct=round(x["risk"].mean(), 2),
                                利確と損切りの比_中央=round(x["rr"].median(), 2), 平均pct=round(x["pct"].mean(), 3), **st))
        md.append(f"### {tf}（{len(data)}銘柄、{span[0].date()}〜{span[1].date()}、前後半の境 {split.date()}）\n\n"
                  + pd.DataFrame(tab).to_markdown(index=False) + "\n")
    pd.DataFrame(allrows).to_csv(OUT / "ema_touch_events.csv", index=False)
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
