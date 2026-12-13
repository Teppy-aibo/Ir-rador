"""12/13 時系列モメンタム（日経平均 ^N225 1965〜、価格指数＝配当なし、現金の金利0、切り替えごとに0.1%）。
月末の終値で判定し、翌営業日から1か月持つ。過去 L か月の騰落がプラスなら持つ、マイナスなら現金（または売り）。
比べる相手=ずっと持つ。壊す試し: 年代別・前後半・判定日を5営業日ずらす・同じ割合だけランダムに持つ(300回)。
最後に、日経ETFスイング（S4/S3、翌日引け買い・20日・-8%）と組み合わせた時。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from swing_verify import idx, nonoverlap, signals
from weekend_1205 import OUTS, out

COST = 0.001


def stats(dr: np.ndarray, k: np.ndarray) -> tuple[float, float]:
    r = dr[k]
    eq = np.cumprod(1 + r); yrs = len(r) / 245
    return (eq[-1] ** (1 / yrs) - 1) * 100, (eq / np.maximum.accumulate(eq) - 1).min() * 100


def pos_from_monthly(c: pd.Series, look: int, mode: str, shift_days: int = 0, ma: int = 0) -> np.ndarray:
    """日ごとの持ち（1/0/-1）。判定日=月末（shift_days だけ後ろへ）。翌営業日から次の判定日まで。"""
    n = len(c); pos = np.zeros(n)
    me = c.groupby(c.index.to_period("M")).apply(lambda s: s.index[-1])
    dec_idx = [c.index.get_loc(d) for d in me.values]
    dec_idx = [min(i + shift_days, n - 1) for i in dec_idx]
    v = c.values
    if ma:
        m = pd.Series(v).rolling(ma).mean().values
    for a, b in zip(dec_idx[:-1], dec_idx[1:] + [n - 1]):
        if ma:
            sig = 1 if (not np.isnan(m[a]) and v[a] > m[a]) else (-1 if not np.isnan(m[a]) else 0)
        else:
            j = a - int(look * 21)
            if j < 0:
                continue
            sig = 1 if v[a] > v[j] else -1
        p = 1 if sig > 0 else (-1 if mode == "売り" else 0)
        pos[a + 1:b + 1] = p
    return pos


def strat_ret(dr: np.ndarray, pos: np.ndarray) -> np.ndarray:
    r = pos * dr
    ch = np.abs(np.diff(np.r_[0, pos]))
    return r - ch * COST


def main() -> None:
    c = idx("^N225"); n = len(c)
    v = c.values; dr = np.r_[0, v[1:] / v[:-1] - 1]
    yr = c.index.year.values
    start = np.searchsorted(c.index, pd.Timestamp("1966-06-01"))
    k_all = np.arange(n) >= start
    out(f"日経 {c.index[start].date()}〜{c.index[-1].date()}（価格指数・配当なし）")
    a, ad = stats(dr, k_all)
    out(f"ずっと持つ: 年率{a:+.1f}% 最大の下げ{ad:.0f}%")
    rows = []
    variants = [(f"{L}か月", L, "現金", 0) for L in (1, 3, 6, 12)] + [(f"{L}か月（売りも）", L, "売り", 0) for L in (3, 6, 12)] \
        + [("10か月線(210日線)の上", 0, "現金", 210), ("200日線の上（月末判定）", 0, "現金", 200)]
    res = {}
    for nm, L, mode, ma in variants:
        pos = pos_from_monthly(c, L, mode, 0, ma)
        sr = strat_ret(dr, pos)
        res[nm] = (pos, sr)
        a1, d1 = stats(sr, k_all)
        pos5 = pos_from_monthly(c, L, mode, 5, ma); a5, _ = stats(strat_ret(dr, pos5), k_all)
        line = f"{nm}: 年率{a1:+.1f}% 最大の下げ{d1:.0f}% 持つ割合{(pos[k_all] > 0).mean() * 100:.0f}% 切替/年{np.abs(np.diff(pos[k_all])).sum() / (k_all.sum() / 245):.1f} 5日ずらし{a5:+.1f}%"
        # 年代別（年率、戦略／ずっと）
        parts = []
        for d0 in range(1960, 2030, 10):
            kk = k_all & (yr >= d0) & (yr < d0 + 10)
            if kk.sum() > 200:
                parts.append(f"{d0}年代 {stats(sr, kk)[0]:+.1f}/{stats(dr, kk)[0]:+.1f}")
        h = start + (n - start) // 2
        k1 = k_all & (np.arange(n) < h); k2 = k_all & (np.arange(n) >= h)
        line += f" | 前半{stats(sr, k1)[0]:+.1f}/{stats(dr, k1)[0]:+.1f} 後半{stats(sr, k2)[0]:+.1f}/{stats(dr, k2)[0]:+.1f} | " + ", ".join(parts)
        # ランダム: 同じ持つ割合で月ごとにランダム
        rng = np.random.default_rng(0)
        months = c.index.to_period("M").values
        um = pd.unique(months); frac = (pos[k_all] > 0).mean()
        rnd = []
        for _ in range(300):
            pick = set(um[rng.random(len(um)) < frac])
            pr = np.array([1.0 if m in pick else 0.0 for m in months])
            rnd.append(stats(strat_ret(dr, pr), k_all)[0])
        rnd = np.array(rnd)
        line += f" | ランダム同割合 中央{np.median(rnd):+.1f}% 95%点{np.percentile(rnd, 95):+.1f}% 上回った割合{(rnd >= a1).mean() * 100:.0f}%"
        out(line)
    # 直近の判定
    for nm in ("12か月", "6か月", "3か月", "10か月線(210日線)の上"):
        out(f"今の持ち {nm}: {'持つ' if res[nm][0][-1] > 0 else '持たない'}")
    out(f"日経 最新 {c.index[-1].date()} {v[-1]:,.0f}、12か月前比 {(v[-1] / v[-253] - 1) * 100:+.1f}%、6か月前比 {(v[-1] / v[-127] - 1) * 100:+.1f}%、210日線 {np.mean(v[-210:]):,.0f}")
    # 組み合わせ: スイング（S4/S3）
    sig = signals(c)
    sw = np.zeros(n)
    for key in ("S4 20日-12%以下", "S3 月火-2〜-4%"):
        for p in nonoverlap(sig[key].fillna(False), 21):
            b = p + 1
            if b >= n:
                continue
            e = min(b + 20, n - 1)
            for j in range(b + 1, e + 1):
                if v[j] <= v[b] * 0.92:
                    e = min(j + 1, n - 1); break
            sw[b + 1:e + 1] = 1
    a2, d2 = stats(strat_ret(dr, sw), k_all)
    out(f"スイングだけ（S4/S3）: 年率{a2:+.1f}% 最大の下げ{d2:.0f}% 持つ割合{sw[k_all].mean() * 100:.0f}%")
    for nm in ("12か月", "6か月", "10か月線(210日線)の上"):
        comb = np.maximum(res[nm][0].clip(0, 1), sw)
        a3, d3 = stats(strat_ret(dr, comb), k_all)
        h = start + (n - start) // 2
        k1 = k_all & (np.arange(n) < h); k2 = k_all & (np.arange(n) >= h)
        out(f"{nm} ＋ スイング: 年率{a3:+.1f}% 最大の下げ{d3:.0f}% 持つ割合{comb[k_all].mean() * 100:.0f}% 前半{stats(strat_ret(dr, comb), k1)[0]:+.1f} 後半{stats(strat_ret(dr, comb), k2)[0]:+.1f}")
    for since in (2000, 2013):
        kk = k_all & (yr >= since)
        s = ", ".join(f"{nm} {stats(res[nm][1], kk)[0]:+.1f}%/{stats(res[nm][1], kk)[1]:.0f}%" for nm in ("12か月", "6か月", "10か月線(210日線)の上"))
        out(f"{since}〜: ずっと {stats(dr, kk)[0]:+.1f}%/{stats(dr, kk)[1]:.0f}%、{s}")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
