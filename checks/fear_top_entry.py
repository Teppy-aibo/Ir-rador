"""恐怖相場（前夜VIX25以上）×RSI70以上で天井の足（高値圏の十字線・陽の陰はらみ・高値圏の長い上ヒゲ）が出た株を
翌朝の寄りで空売りする入り方として測る（12/17 ユーザー「ふるいというかエントリーは？」）。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary とログ。

入り: 合図の翌日の寄りで空売り（同じ株・同じ日に形が重なっても1回）
損切り: 合図の日の高値の0.5%上に逆指値（寄りがそれより上なら寄りで切る）
出口: 5・10・20日目の引け、または損切り
R: 入りから損切りまでの幅を1R
比べる: そのまま空売り（生）と、同じ金額の日経ETF(1321)買いを組み合わせた場合（指数の上げ下げを消す）
"""
from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

import textbook_patterns as tp
from week_flow import UNIV, download, prime_codes

NAMES = {"2 十字線 高値圏→売り", "3 陽の陰はらみ→売り", "2 長い上ヒゲ 高値圏→売り"}
COST = 0.1
STOP_PAD = 0.005


def trades(code: str, b: pd.DataFrame, bench: pd.DataFrame, reg: dict) -> list[dict]:
    o, h, l, c = (b[k].to_numpy() for k in ("open", "high", "low", "close"))
    bo = bench["open"].reindex(b.index).to_numpy()
    bc = bench["close"].reindex(b.index).to_numpy()
    days = sorted({t for t, nm, _ in tp.signals(b) if nm in NAMES})
    out = []
    for t in days:
        if not (reg["fear"][t].startswith("恐怖") and reg["rsi"][t] == "RSI70以上"):
            continue
        row = dict(code=code, sig=b.index[t], fear=True)
        if t + 1 >= len(c):
            row.update(entry=None)
            out.append(row)
            continue
        e = o[t + 1]
        stop = h[t] * (1 + STOP_PAD)
        if e >= stop:  # 寄りで損切りの値を超えた＝入らない
            row.update(entry=b.index[t + 1], skip=True)
            out.append(row)
            continue
        risk = (stop - e) / e * 100
        row.update(entry=b.index[t + 1], risk=risk, skip=False)
        for hd in (5, 10, 20):
            end = t + hd
            if end >= len(c):
                continue
            px, j_out = c[end], end
            for j in range(t + 1, end + 1):
                if h[j] >= stop:
                    px, j_out = max(o[j], stop) if j > t + 1 else stop, j
                    break
            raw = (e - px) / e * 100 - COST
            idx = (bc[j_out] / bo[t + 1] - 1) * 100 if bo[t + 1] > 0 and bc[j_out] > 0 else np.nan
            if abs(raw) > 80:
                continue
            row[f"raw{hd}"] = raw
            row[f"hedge{hd}"] = raw + idx - COST
            row[f"R{hd}"] = raw / risk
            row[f"stopped{hd}"] = j_out < end
        out.append(row)
    return out


def summ(x: pd.Series, d: pd.Series) -> str:
    x = x.dropna()
    if x.empty:
        return "0回"
    byday = x.groupby(d[x.index]).mean()
    n = len(byday)
    t = byday.mean() / (byday.std(ddof=1) / math.sqrt(n)) if n > 1 and byday.std(ddof=1) > 0 else 0
    return f"{len(x)}回/{n}日 平均{x.mean():+.2f} 中央{x.median():+.2f} 勝率{(x > 0).mean() * 100:.0f}% t{t:.2f} 最悪{x.min():+.1f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    data = download(["1321.T", "^VIX"] + [f"{x}.T" for x in codes], "10y")
    bench, vix = data["1321.T"], data.get("^VIX")
    rows = []
    for x in codes:
        b = data.get(f"{x}.T")
        if b is None or len(b) < 300:
            continue
        rows += trades(x, b, bench, tp.regimes(b, bench, vix))
    df = pd.DataFrame(rows)
    md = [f"## 恐怖×RSI70の天井の足を空売り {a.universe}", ""]
    tr = df[df["entry"].notna() & (df.get("skip") == False)]  # noqa: E712
    md.append(f"合図 {len(df)}回、寄りで損切りの値を超えて入らず {int((df.get('skip') == True).sum())}回、入った {len(tr)}回。1回の損切り幅 中央{tr['risk'].median():.2f}%")  # noqa: E712
    for hd in (5, 10, 20):
        md.append(f"- {hd}日: 生 {summ(tr[f'raw{hd}'], tr['entry'])} ｜ 指数買いと組む {summ(tr[f'hedge{hd}'], tr['entry'])} ｜ R {summ(tr[f'R{hd}'], tr['entry'])} ｜ 損切りにかかった {tr[f'stopped{hd}'].mean() * 100:.0f}%")
    tr = tr.assign(year=pd.to_datetime(tr["entry"]).dt.year)
    md.append("")
    md.append("| 年 | 回数 | 日数 | 20日 生 | 20日 指数と組む | 20日 R |")
    md.append("|---|---|---|---|---|---|")
    for y, g in tr.groupby("year"):
        md.append(f"| {y} | {len(g)} | {g['entry'].nunique()} | {g['raw20'].mean():+.2f} | {g['hedge20'].mean():+.2f} | {g['R20'].mean():+.2f} |")
    same = tr.groupby("entry").size()
    md.append("")
    md.append(f"同じ日に入る数: 中央{same.median():.0f}・最大{same.max()}（{same.idxmax():%Y-%m-%d}）")
    last = df[pd.to_datetime(df["sig"]) >= pd.Timestamp.today() - pd.Timedelta(days=20)]
    md.append(f"直近20日の合図: {len(last)}回 " + ", ".join(f"{r.code}({pd.Timestamp(r.sig):%m/%d})" for r in last.itertuples()))
    v = vix["close"].iloc[-5:] if vix is not None else None
    if v is not None:
        md.append("最近のVIX: " + ", ".join(f"{d:%m/%d} {x:.1f}" for d, x in v.items()))
    text = "\n".join(md)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
