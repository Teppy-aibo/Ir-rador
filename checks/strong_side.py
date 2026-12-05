"""三角の「強い辺」タッチ（12/5 ユーザー案）を5分足60日で測る。heavy-check から手動で動かす。

案: 地合いの向きで三角の強い辺が決まる。下げ地合い＝上の辺に触れて離れる所で売り、上げ地合い＝下の辺に触れて離れる所で買い。
    三角の内側でも入る。出口は三角の反対側の内側。抜けたら順張りで入り直す。
機械の再現:
  三角 = 直近 W 本の5分足の高値と安値にそれぞれ直線を当てはめ、上の線が下向き(か横)・下の線が上向き(か横)で、
         最後の幅が最初の幅より狭く、最後の幅が0.6%以上（中で取れる幅がある）。
  触れて離れる = 次の足の高値が上の線(の延長)の0.1%内まで届き、終値は線の下（売り）。買いは逆。
  2回目 = 三角の中で同じ辺に、前にも1回触れている（足の高値/安値が線の0.15%内）。
  入り = 触れた足の終値。損切り = 触れた足の高値（買いは安値）の0.2%外、最低0.3%。
  利確 = 反対の辺の手前（幅の15%内側）。それ以外は12本（60分）で手じまい、14:55なら大引け(15:20)。
  地合い: ①その銘柄の寄り→今 ②AI半導体8の平均の寄り→今 ③日経平均の寄り→今。±0.5%超を向きありとする。
  比べる用: 同じ三角の抜け（終値が線の外）で順張り、損切り=反対の辺、同じ出口。
往復0.1%込み。1銘柄で同時に1つだけ。
"""

from __future__ import annotations

import argparse
import os
import time

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, COST, OUTS, dl5m, out, st, table

W = 12


def nikkei5m() -> dict[str, pd.DataFrame]:
    import yfinance as yf
    for _ in range(3):
        try:
            df = yf.download("^N225", period="60d", interval="5m", progress=False, auto_adjust=False)
            break
        except Exception:  # noqa: BLE001
            time.sleep(10)
    else:
        return {}
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    idx = df.index.tz_convert("Asia/Tokyo")
    b = pd.DataFrame({"o": df["Open"].to_numpy(), "c": df["Close"].to_numpy(), "d": idx.strftime("%Y%m%d"), "t": idx.strftime("%H:%M")})
    return {d: g.reset_index(drop=True) for d, g in b.groupby("d")}


def lines(h: np.ndarray, l: np.ndarray):
    x = np.arange(len(h))
    su, iu = np.polyfit(x, h, 1)
    sl, il = np.polyfit(x, l, 1)
    return su, iu, sl, il


def trade(g: pd.DataFrame, k: int, side: str, entry: float, stop: float, target: float | None):
    """k の次の足から。損切り→利確→12本→大引け"""
    sgn = 1 if side == "買い" else -1
    end = min(k + 12, len(g) - 1)
    if g.iloc[k].t >= "14:55":
        end = len(g) - 1
    ex = None
    for j in range(k + 1, end + 1):
        b = g.iloc[j]
        if (sgn > 0 and b.l <= stop) or (sgn < 0 and b.h >= stop):
            ex = min(b.o, stop) if sgn > 0 else max(b.o, stop)
            break
        if target is not None and ((sgn > 0 and b.h >= target) or (sgn < 0 and b.l <= target)):
            ex = max(b.o, target) if sgn > 0 else min(b.o, target)
            break
    if ex is None:
        ex = g.iloc[end].c
    r1 = abs(entry - stop)
    return (sgn * (ex - entry)) / r1 - COST / 100 * entry / r1, sgn * (ex / entry - 1) * 100 - COST, end


def run(d5: dict[str, pd.DataFrame], codes: list[str], label: str, nk: dict, peers: list[str]) -> None:
    out(f"\n## 三角の強い辺タッチ（{label}・5分足60日・{W}本の三角）")
    # 仲間の平均の寄り→今（日付・時刻ごと）
    peer = {}
    for c in peers:
        b = d5.get(c)
        if b is None:
            continue
        for d, g in b.groupby("d"):
            o0 = g.iloc[0].o
            for t, cc in zip(g.t, g.c):
                peer.setdefault((d, t), []).append((cc / o0 - 1) * 100)
    rows = []
    for code in codes:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in b.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 40:
                continue
            o0 = g.iloc[0].o
            ng = nk.get(d)
            busy = -1
            for k in range(W, len(g) - 1):
                if k <= busy or g.iloc[k].t < "09:45" or g.iloc[k].t > "14:50":
                    continue
                win = g.iloc[k - W:k]
                su, iu, sl, il = lines(win.h.to_numpy(), win.l.to_numpy())
                up_k, lo_k = su * W + iu, sl * W + il  # 次の足（k）の位置へ延長
                w0, w1 = iu - il, up_k - lo_k
                mid = (up_k + lo_k) / 2
                if not (su <= 0.0002 * mid and sl >= -0.0002 * mid and w1 < w0 and w1 / mid >= 0.006):
                    continue
                x = g.iloc[k]
                now = x.c
                own = (now / o0 - 1) * 100
                pa = np.mean(peer.get((d, x.t), [np.nan]))
                nkv = np.nan
                if ng is not None and (ng.t == x.t).any():
                    nkv = (ng[ng.t == x.t].c.iloc[0] / ng.iloc[0].o - 1) * 100
                xs = np.arange(W)
                upl, lol = su * xs + iu, sl * xs + il
                n_up = int((np.abs(win.h.to_numpy() - upl) / upl <= 0.001).sum())
                n_lo = int((np.abs(win.l.to_numpy() - lol) / lol <= 0.001).sum())
                ev = None
                if x.h >= up_k * 0.999 and x.c < up_k:  # 上の辺に触れて離れた → 売り
                    stop = max(x.h * 1.002, x.c * 1.003)
                    tgt = lo_k + 0.15 * w1
                    R, P, end = trade(g, k, "売り", x.c, stop, tgt)
                    ev = dict(kind="touch", side=-1, prev=n_up == 1, R=R, P=P)
                elif x.l <= lo_k * 1.001 and x.c > lo_k:  # 下の辺に触れて離れた → 買い
                    stop = min(x.l * 0.998, x.c * 0.997)
                    tgt = up_k - 0.15 * w1
                    R, P, end = trade(g, k, "買い", x.c, stop, tgt)
                    ev = dict(kind="touch", side=1, prev=n_lo == 1, R=R, P=P)
                elif x.c > up_k:  # 上抜け → 順張り買い
                    R, P, end = trade(g, k, "買い", x.c, lo_k, None)
                    ev = dict(kind="break", side=1, prev=True, R=R, P=P)
                elif x.c < lo_k:
                    R, P, end = trade(g, k, "売り", x.c, up_k, None)
                    ev = dict(kind="break", side=-1, prev=True, R=R, P=P)
                if ev is None:
                    continue
                busy = end
                ev.update(d=d, code=code, t=x.t, own=own, peer=pa, nk=nkv, am=x.t < "11:30")
                rows.append(ev)
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return

    def agree(col, th=0.5):
        v = ev[col]
        return ((v > th) & (ev.side > 0)) | ((v < -th) & (ev.side < 0)), ((v > th) & (ev.side < 0)) | ((v < -th) & (ev.side > 0))

    T, B = ev.kind == "touch", ev.kind == "break"
    res = [st("辺タッチ 全部（地合いを見ない）", ev[T].R, ev[T].d)]
    for col, nm in [("own", "①その銘柄の寄り→今"), ("peer", "②AI半導体8の平均"), ("nk", "③日経平均")]:
        a, o = agree(col)
        res.append(st(f"辺タッチ 地合いと同じ向き（{nm}）", ev[T & a].R, ev[T & a].d))
        res.append(st(f"辺タッチ 地合いと逆向き（{nm}）", ev[T & o].R, ev[T & o].d))
    a, _ = agree("peer")
    res.append(st("辺タッチ 同じ向き(②)＋ちょうど2回目（前に1回だけ触れている）", ev[T & a & ev.prev].R, ev[T & a & ev.prev].d))
    res.append(st("辺タッチ 同じ向き(②)＋前場", ev[T & a & ev.am].R, ev[T & a & ev.am].d))
    res.append(st("辺タッチ 同じ向き(②)＋後場", ev[T & a & ~ev.am].R, ev[T & a & ~ev.am].d))
    a2, _ = agree("peer", 1.5)
    res.append(st("辺タッチ 同じ向き(②が±1.5%超＝強い地合い)", ev[T & a2].R, ev[T & a2].d))
    res.append(st("比べる用: 抜けで順張り 全部", ev[B].R, ev[B].d))
    ab, ob = agree("peer")
    res.append(st("比べる用: 抜けで順張り 地合いと同じ向き(②)", ev[B & ab].R, ev[B & ab].d))
    table("1回=1R（往復0.1%込み）", res)
    pc = [st("辺タッチ 全部（%）", ev[T].P, ev[T].d, "%"), st("辺タッチ 同じ向き(②)（%）", ev[T & a].P, ev[T & a].d, "%"),
          st("抜けで順張り 同じ向き(②)（%）", ev[B & ab].P, ev[B & ab].d, "%")]
    table("同じものを%で", pc)
    x = ev[T & a & (ev.code == "6857") & (ev.d == "20261204")]
    out("12/4アドテストの辺タッチ（同じ向き②）: " + (", ".join(f"{r.t} {'売' if r.side < 0 else '買'} {r.R:+.2f}R" for r in x.itertuples()) or "なし"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="AI半導体")
    a = ap.parse_args()
    codes = AI8 if a.universe == "AI半導体" else sorted(set(UNIV["大型108"]) | set(AI8))
    d5 = dl5m(codes)
    nk = nikkei5m()
    out(f"日経5分足 {len(nk)}日")
    global W
    for w in (12, 18):
        W = w
        run(d5, AI8, "AI半導体8", nk, AI8)
    if a.universe != "AI半導体":
        W = 12
        run(d5, [c for c in codes if c not in AI8], "大型100（地合い②はAI半導体8のまま）", nk, AI8)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
