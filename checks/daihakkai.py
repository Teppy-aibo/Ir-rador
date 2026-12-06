"""大発会（年明け最初の取引日）は上がって終わることが多いか（12/6 ユーザーの問い）。heavy-check から手動で動かす。
日経平均(^N225)・TOPIX連動ETF(1306)の日足。前日比（大納会の終値→大発会の終値）と、寄り→引け。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import yfinance as yf

from weekend_1205 import OUTS, out, table


def main() -> None:
    for sym, name in (("^N225", "日経平均"), ("1306.T", "TOPIX連動ETF")):
        df = yf.download(sym, start="1990-01-01", progress=False, auto_adjust=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna()
        y = df.index.year
        first = df.index[np.r_[True, y[1:] != y[:-1]]][1:]
        rows = []
        for d in first:
            i = df.index.get_loc(d)
            p, x = df.iloc[i - 1], df.iloc[i]
            n5 = df.iloc[min(i + 4, len(df) - 1)]
            rows.append({"年": d.year, "日": d.strftime("%m/%d"), "前日比%": round((x.Close / p.Close - 1) * 100, 2),
                         "寄り→引け%": round((x.Close / x.Open - 1) * 100, 2), "窓%": round((x.Open / p.Close - 1) * 100, 2),
                         "5日後の引けまで%": round((n5.Close / p.Close - 1) * 100, 2)})
        ev = pd.DataFrame(rows)
        out(f"\n## {name} 大発会 {len(ev)}回（{ev.年.min()}〜{ev.年.max()}）")
        for lab, x in (("全部", ev), ("直近10年", ev[ev.年 >= ev.年.max() - 9])):
            out(f"{lab}: 前日比 プラス{(x['前日比%'] > 0).mean() * 100:.0f}% 平均{x['前日比%'].mean():+.2f}% 中央値{x['前日比%'].median():+.2f}% / "
                f"寄り→引け プラス{(x['寄り→引け%'] > 0).mean() * 100:.0f}% 平均{x['寄り→引け%'].mean():+.2f}% / 窓 平均{x['窓%'].mean():+.2f}% / 5日後 平均{x['5日後の引けまで%'].mean():+.2f}%")
        table(f"{name} 年ごと", ev.to_dict("records"))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
