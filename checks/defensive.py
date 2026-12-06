"""ディフェンシブ銘柄は半導体が下げた日に上がるか（12/6 ユーザーの問い、日本空調サービス4658）。heavy-check から手動で動かす。
日足3年。AI半導体8の平均・1306(TOPIX)・4658 と比べる銘柄（ディフェンシブの代表）。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import yfinance as yf

from weekend_1205 import AI8, OUTS, out, table

CMP = {"4658": "日本空調サービス", "1969": "高砂熱学", "9347": "日本管財HD", "9020": "JR東日本", "2914": "JT", "4502": "武田", "9432": "NTT"}


def main() -> None:
    syms = [f"{c}.T" for c in list(CMP) + AI8 + ["1306"]]
    df = yf.download(syms, period="3y", interval="1d", progress=False, auto_adjust=True)["Close"]
    r = df.pct_change(fill_method=None) * 100
    r[r.abs() > 30] = np.nan  # 分割の跳ね
    semi = r[[f"{c}.T" for c in AI8]].mean(axis=1)
    tpx = r["1306.T"]
    rows = []
    for c, name in CMP.items():
        x = r[f"{c}.T"]
        ok = x.notna() & semi.notna() & tpx.notna()
        x, s, t = x[ok], semi[ok], tpx[ok]
        beta = np.polyfit(t, x, 1)[0]
        resid_semi = np.corrcoef(x - beta * t, s - np.polyfit(t, s, 1)[0] * t)[0, 1]
        def grp(m):
            return f"{x[m].mean():+.2f}%（TOPIX {t[m].mean():+.2f}%）勝率{(x[m] > 0).mean() * 100:.0f}% {int(m.sum())}日"
        rows.append({"銘柄": name, "TOPIXとの連動(β)": round(beta, 2), "半導体との相関": round(np.corrcoef(x, s)[0, 1], 2),
                     "TOPIXの分を除いた半導体との相関": round(resid_semi, 2),
                     "半導体-3%以下の日": grp(s <= -3), "半導体-3%以下でTOPIX-1%未満の日": grp((s <= -3) & (t > -1)),
                     "半導体+3%以上の日": grp(s >= 3)})
    table("日足3年: 半導体（AI半導体8の平均）が大きく動いた日の各銘柄", rows)
    # 半導体の下げが続いた週（5日-8%以下）の後5日
    s5 = semi.rolling(5).sum()
    for c, name in [("4658", "日本空調サービス")]:
        x5 = r[f"{c}.T"].rolling(5).sum()
        m = s5 <= -8
        out(f"{name}: 半導体が5日で-8%以下の時の同じ5日 平均{x5[m].mean():+.2f}%（TOPIX {tpx.rolling(5).sum()[m].mean():+.2f}%・{int(m.sum())}日分）")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
