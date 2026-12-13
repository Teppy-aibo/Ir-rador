"""12/13 極値理論（一般化パレート分布 GPD）を使った個別株の型5つ。大型108＋AI半導体・日足10年・往復0.1%込み・日経比。
極端の物差し: その銘柄の対数リターンを前日までの変動の大きさ(EWMA λ=0.94)で割った値 z を使い、過去500日の z の
裾（上位10%を超えた分）に GPD を当てはめ、200日に1回(99.5%)の大きさを「極端」とする（月の最初の営業日に当てはめ直す）。
 E1 その銘柄だけの極端な下げ（日経は-2%より浅い）→ 翌朝の寄りで買い、5日/10日後の引け
 E2 その銘柄だけの極端な上げ → 翌朝の寄りで買い（続く）、5日/10日後の引け（マイナスなら逆＝売りが有利）
 E3 下の裾の太さ（GPD の形 ξ、過去250日の損失）: 月初に一番細い10銘柄／一番太い10銘柄を買って1か月
 E4 裾の左右差（上の99%点÷下の99%点）: 月初に宝くじ型（上に太い）10銘柄／その逆10銘柄を買って1か月
 E5 出来高の極端（60日中央値比の対数に GPD、99.5%）の日: 引けが日中の値幅の上30%なら買い・下30%なら売り、翌朝寄り→10日後
比べる相手: 同じ期間の日経（翌朝の寄り→出口の引け）、全部の銘柄・全部の日に同じ持ち方をした平均。
"""
from __future__ import annotations

import os
import warnings

import numpy as np
import pandas as pd
from scipy.stats import genpareto

from week_flow import UNIV, download
from weekend_1205 import OUTS, out, st, table

warnings.filterwarnings("ignore")
COST = 0.1


def gpd_q(x: np.ndarray, p: float, thr_q: float = 0.90) -> tuple[float, float]:
    """x の上の裾に GPD。戻り値 (p の分位点, 形 ξ)。"""
    x = x[np.isfinite(x)]
    if len(x) < 100:
        return np.nan, np.nan
    u = np.quantile(x, thr_q); exc = x[x > u] - u
    if len(exc) < 15:
        return np.nan, np.nan
    try:
        xi, _, beta = genpareto.fit(exc, floc=0)
    except Exception:  # noqa: BLE001
        return np.nan, np.nan
    zeta = len(exc) / len(x)
    if abs(xi) < 1e-6:
        q = u + beta * np.log(zeta / (1 - p))
    else:
        q = u + beta / xi * (((1 - p) / zeta) ** (-xi) - 1)
    return q, xi


def main() -> None:
    import yfinance as yf
    syms = sorted(set(UNIV["大型108"]) | set(UNIV["AI半導体"]))
    data = download([f"{x}.T" for x in syms], "10y")
    nk = yf.download("^N225", period="10y", interval="1d", progress=False, auto_adjust=False)
    nk = nk.droplevel(1, axis=1) if isinstance(nk.columns, pd.MultiIndex) else nk
    nk.index = pd.to_datetime(nk.index).tz_localize(None).normalize()
    nkc = nk["Close"]; nko = nk["Open"]
    nkr = np.log(nkc / nkc.shift(1))
    ev = {k: [] for k in ("E1_5", "E1_10", "E1all_5", "E2_5", "E2_10", "E5up", "E5dn", "BASE5", "BASE10")}
    evd = {k: [] for k in ev}
    rel = {k: [] for k in ev}
    monthly = {}  # date -> list of (code, xiL, asym, fwd21rel)
    for s_, b in data.items():
        ch = b.close.pct_change().abs()
        if (ch > 0.4).any():
            b = b[b.index > ch[ch > 0.4].index.max()]
        if len(b) < 700:
            continue
        o, h, l, c, vol = (b[x].values for x in ("open", "high", "low", "close", "volume"))
        r = np.r_[np.nan, np.diff(np.log(c))]
        sig2 = pd.Series(r).fillna(0).pow(2).ewm(alpha=0.06).mean().shift(1).values
        z = r / np.sqrt(sig2)
        lv = np.log(np.maximum(vol, 1) / pd.Series(vol).rolling(60).median().shift(1).values)
        nkr_b = nkr.reindex(b.index).values
        nkc_b = nkc.reindex(b.index).values; nko_b = nko.reindex(b.index).values
        n = len(c)
        qU = qL = qV = np.nan
        for t in range(520, n - 11):
            if b.index[t].month != b.index[t - 1].month or not np.isfinite(qL):
                w = z[t - 500:t]
                qU, _ = gpd_q(w, 0.995); qL, _ = gpd_q(-w, 0.995)
                qV, _ = gpd_q(lv[t - 500:t], 0.995)
                # 月ごとの裾（生の対数リターン、過去250日）
                rr = r[t - 250:t]
                qr, _ = gpd_q(rr, 0.99); ql, xil = gpd_q(-rr, 0.99)
                e = min(t + 21, n - 1)
                fr = (c[e] / o[t] - 1) * 100 - COST
                bm = (nkc_b[e] / nko_b[t] - 1) * 100 if np.isfinite(nkc_b[e] * nko_b[t]) else np.nan
                monthly.setdefault(b.index[t], []).append((s_, xil, qr / ql if ql and ql > 0 else np.nan, fr - bm, np.nanstd(rr), np.nanmean(rr[-120:]) - 0))

            def rec(key, hold, sign=1):
                e = t + hold
                pr = sign * (c[e] / o[t + 1] - 1) * 100 - COST
                bm = sign * (nkc_b[e] / nko_b[t + 1] - 1) * 100 if np.isfinite(nkc_b[e] * nko_b[t + 1]) else np.nan
                ev[key].append(pr); evd[key].append(b.index[t]); rel[key].append(pr - bm)
            if t % 5 == 0:
                rec("BASE5", 5); rec("BASE10", 10)
            if not np.isfinite(z[t]):
                continue
            if np.isfinite(qL) and z[t] < -qL:
                rec("E1all_5", 5)
                if np.isfinite(nkr_b[t]) and nkr_b[t] > np.log(0.98):
                    rec("E1_5", 5); rec("E1_10", 10)
            if np.isfinite(qU) and z[t] > qU and np.isfinite(nkr_b[t]) and nkr_b[t] < np.log(1.02):
                rec("E2_5", 5); rec("E2_10", 10)
            if np.isfinite(qV) and lv[t] > qV and h[t] > l[t]:
                pos = (c[t] - l[t]) / (h[t] - l[t])
                if pos >= 0.7:
                    rec("E5up", 10)
                elif pos <= 0.3:
                    rec("E5dn", 10, sign=-1)
    nm = {"BASE5": "比べる相手: 全部の銘柄・日 5日", "BASE10": "比べる相手: 全部の銘柄・日 10日",
          "E1all_5": "E1' 極端な下げ（日経の下げの日も含む）5日", "E1_5": "E1 その銘柄だけの極端な下げ→買い 5日",
          "E1_10": "E1 同 10日", "E2_5": "E2 その銘柄だけの極端な上げ→買い 5日", "E2_10": "E2 同 10日",
          "E5up": "E5 出来高の極端×引けが上→買い 10日", "E5dn": "E5 出来高の極端×引けが下→売り 10日"}
    rows = []
    for k in ("BASE5", "BASE10", "E1all_5", "E1_5", "E1_10", "E2_5", "E2_10", "E5up", "E5dn"):
        rows.append(st(nm[k], ev[k], evd[k], unit="%"))
        rows.append(st(nm[k] + "（日経比）", rel[k], evd[k], unit="%"))
    table("E1・E2・E5 出来事の型（手数料込み、売りは符号を逆にした値）", rows)
    for k in ("E1_5", "E1_10", "E2_10", "E5up", "E5dn"):
        x = pd.Series(rel[k], index=pd.to_datetime(evd[k])).dropna()
        y = x.groupby(x.index.year).agg(["size", "mean"])
        out(f"{nm[k]} 日経比・年別: " + ", ".join(f"{i}:{int(r_['size'])}回{r_['mean']:+.2f}" for i, r_ in y.iterrows()))
    # E3・E4 月ごと
    ov = []
    rows = []; res = {k: ([], []) for k in ("E3細", "E3太", "E4宝くじ", "E4逆", "全部", "荒い10", "6か月強い10", "宝くじ−全部", "宝くじ−荒い10", "荒さをそろえた宝くじ")}
    for d, lst in sorted(monthly.items()):
        df = pd.DataFrame(lst, columns=["code", "xiL", "asym", "rel", "vol", "mom"]).dropna()
        if len(df) < 40:
            continue
        a = df.sort_values("xiL"); b2 = df.sort_values("asym")
        vv = df.sort_values("vol"); mm = df.sort_values("mom")
        # 荒さをそろえる: 荒さで5つに分け、それぞれの中で左右差が上位2銘柄
        df["vq"] = pd.qcut(df.vol, 5, labels=False, duplicates="drop")
        neu = df.sort_values("asym").groupby("vq").tail(2)
        for key, part in (("E3細", a.head(10)), ("E3太", a.tail(10)), ("E4逆", b2.head(10)), ("E4宝くじ", b2.tail(10)), ("全部", df),
                          ("荒い10", vv.tail(10)), ("6か月強い10", mm.tail(10)), ("荒さをそろえた宝くじ", neu)):
            res[key][0].append(part.rel.mean()); res[key][1].append(d)
        res["宝くじ−全部"][0].append(b2.tail(10).rel.mean() - df.rel.mean()); res["宝くじ−全部"][1].append(d)
        res["宝くじ−荒い10"][0].append(b2.tail(10).rel.mean() - vv.tail(10).rel.mean()); res["宝くじ−荒い10"][1].append(d)
        ov.append(len(set(b2.tail(10).code) & set(vv.tail(10).code)))
    nm2 = {"E3細": "E3 下の裾が一番細い10銘柄（日経比・1か月）", "E3太": "E3 下の裾が一番太い10銘柄", "E4宝くじ": "E4 上に太い宝くじ型10銘柄",
           "E4逆": "E4 下に太い10銘柄（宝くじ型の逆）", "全部": "比べる相手: 全部の銘柄", "荒い10": "値動きが一番荒い10銘柄",
           "6か月強い10": "6か月の上げが一番大きい10銘柄", "宝くじ−全部": "宝くじ型 − 全部（差）", "宝くじ−荒い10": "宝くじ型 − 荒い10（差）",
           "荒さをそろえた宝くじ": "荒さの5グループごとに左右差の上位2銘柄"}
    for k in res:
        rows.append(st(nm2[k], res[k][0], res[k][1], unit="%"))
    table("E3・E4 月ごとの銘柄選び（月の最初の営業日の寄りで買い、21営業日後の引け）", rows)
    out(f"宝くじ型10と荒い10の重なり 平均{np.mean(ov):.1f}銘柄")
    for k in ("宝くじ−全部", "宝くじ−荒い10"):
        x = pd.Series(res[k][0], index=pd.to_datetime(res[k][1]))
        y = x.groupby(x.index.year).mean()
        out(f"{nm2[k]} 年別: " + ", ".join(f"{i}:{v:+.2f}" for i, v in y.items()))
    out(f"月ごとの銘柄数 平均{np.mean([len(v) for v in monthly.values()]):.1f}")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
