"""12/11 スイング3: 「ほどほどの下げの後の反発」を1つの型として測る。heavy-check から手動で動かす（universe は使わない）。
A 指数だけ（^N225 1965〜、手数料0.1%込み）: 合図の日の引けで買い→N日後の引け。比べる相手=全部の日の同じN日。
   合図: ①1日で-2〜-4% ②5日で-4〜-8% ③月火で-2〜-4%（水曜の引けで買う）④20日で-6〜-12% ⑤各の「下げすぎ」側（-4%以下・-8%以下・-4%以下・-12%以下）
B 銘柄選び（大型108・日足10年）: ①②の合図の日に、5日の下げが大きい順に5銘柄／小さい順に5銘柄／全部 を買って5日・10日。日経比も出す。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from week_flow import UNIV, download
from weekend_1205 import OUTS, out, st, table

COST = 0.1


def main() -> None:
    import yfinance as yf
    nk = yf.download("^N225", period="max", interval="1d", progress=False, auto_adjust=False)
    nk = nk.droplevel(1, axis=1) if isinstance(nk.columns, pd.MultiIndex) else nk
    c = nk["Close"].dropna(); c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
    out(f"日経 {c.index[0].date()}〜{c.index[-1].date()} {len(c)}日")
    r1 = (c / c.shift(1) - 1) * 100; r5 = (c / c.shift(5) - 1) * 100; r20 = (c / c.shift(20) - 1) * 100
    fwd = {n: (c.shift(-n) / c - 1) * 100 - COST for n in (3, 5, 10, 20)}
    # 月火（前週金曜→火曜）
    wk = c.index.to_period("W-FRI")
    mt = pd.Series(np.nan, index=c.index)
    s = pd.Series(c.values, index=c.index)
    g = {k: v for k, v in s.groupby(wk)}; ks = sorted(g)
    for j in range(1, len(ks)):
        cur, prev = g[ks[j]], g[ks[j - 1]]
        tue = cur[cur.index.dayofweek <= 1]; wed = cur[cur.index.dayofweek == 2]
        if len(tue) and len(wed):
            mt[wed.index[0]] = (tue.iloc[-1] / prev.iloc[-1] - 1) * 100
    sig = {"①1日-2〜-4%": (r1 <= -2) & (r1 > -4), "①'1日-4%以下": r1 <= -4,
           "②5日-4〜-8%": (r5 <= -4) & (r5 > -8), "②'5日-8%以下": r5 <= -8,
           "③月火-2〜-4%(水曜引け)": (mt <= -2) & (mt > -4), "③'月火-4%以下": mt <= -4,
           "④20日-6〜-12%": (r20 <= -6) & (r20 > -12), "④'20日-12%以下": r20 <= -12}
    for n in (5, 10, 20):
        rows = [st(f"全部の日（比べる相手）{n}日", fwd[n].dropna(), fwd[n].dropna().index, unit="%")]
        for nm, m in sig.items():
            # 同じ合図が続く日は最初の日だけ（重なりを減らす）
            first = m & ~m.shift(1, fill_value=False)
            x = fwd[n][first].dropna()
            rows.append(st(f"{nm} {n}日", x, x.index, unit="%"))
        table(f"A 指数 {n}日後（1965〜、最初の日だけ）", rows)
    for nm in ("①1日-2〜-4%", "②5日-4〜-8%", "③月火-2〜-4%(水曜引け)"):
        m = sig[nm] & ~sig[nm].shift(1, fill_value=False)
        x = fwd[5][m].dropna()
        dec = x.groupby((x.index.year // 10) * 10).agg(["size", "mean"])
        base = fwd[5].dropna().groupby((fwd[5].dropna().index.year // 10) * 10).mean()
        out(f"{nm} 5日・年代別（平均%／全部の日）: " + ", ".join(f"{k}年代:{int(r['size'])}回 {r['mean']:+.2f}/{base.get(k, np.nan):+.2f}" for k, r in dec.iterrows()))

    out("\n## B 合図の日の銘柄選び（大型108・日足10年、引けで買い）")
    data = download([f"{x}.T" for x in UNIV["大型108"]], "10y")
    for s_ in list(data):
        b = data[s_]; ch = b.close.pct_change().abs()
        if (ch > 0.4).any():
            data[s_] = b[b.index > ch[ch > 0.4].index.max()]
    C = pd.DataFrame({k: v.close for k, v in data.items()}).sort_index()
    C = C[C.index >= c.index[-1] - pd.Timedelta(days=3650)]
    s5 = (C / C.shift(5) - 1) * 100
    rows = []
    for nm in ("①1日-2〜-4%", "②5日-4〜-8%", "③月火-2〜-4%(水曜引け)", "④20日-6〜-12%"):
        m = sig[nm] & ~sig[nm].shift(1, fill_value=False)
        days = [d for d in m[m].index if d in C.index]
        for n in (5, 10):
            fw = (C.shift(-n) / C - 1) * 100 - COST
            nkf = fwd[n]
            top, bot, al, ds = [], [], [], []
            for d in days:
                v = s5.loc[d].dropna(); f = fw.loc[d]
                v = v[f.reindex(v.index).notna()]
                if len(v) < 20 or np.isnan(nkf.get(d, np.nan)):
                    continue
                top.append(f[v.nsmallest(5).index].mean() - nkf[d] - COST * 0)
                bot.append(f[v.nlargest(5).index].mean() - nkf[d])
                al.append(f[v.index].mean() - nkf[d]); ds.append(d)
            rows += [st(f"{nm} {n}日 一番下げた5銘柄（日経比）", top, ds, unit="%"),
                     st(f"{nm} {n}日 一番下げなかった5銘柄（日経比）", bot, ds, unit="%"),
                     st(f"{nm} {n}日 全部（日経比）", al, ds, unit="%")]
    table("B 合図の日の銘柄選び（日経比）", rows)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
