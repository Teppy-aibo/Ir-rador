"""ユーザーが目で引く三角に近い機械版（12/6）。heavy-check から手動で動かす。

12/6 にユーザーが三井不動産30日に手で三角を17個描いた。機械（12本の回帰線）とはほぼ重ならず、
ユーザーの三角は 1〜3時間（5分足12〜36本）で、寄りや急な動きの後の山・谷が起点だった。
そこで「山と谷（ジグザグ）を結ぶ三角」にする:
  山・谷: 直前の山（谷）から、揺れの幅 THR だけ反対に動いたら確定（確定した時点までの情報だけを使う）。
          揺れの幅 = 直近60本の5分足1本の値幅（高値−安値）の中央値 × MULT。その日の寄りの足の高値・安値も起点の候補にする。
  三角:   その日の最後の山2つ（下がっていく、か横ばい）と谷2つ（上がっていく、か横ばい）を結ぶ。
          1つ目の点から今まで12〜36本、山と谷が交互、狭まる（今の幅が1つ目の点の幅の0.7倍未満）、
          途中の終値が線の外に出ていない（はみ出しは揺れの幅の半分まで）＝荒い所は三角と見ない。
  入る:   三角ができた後、5分足の終値で線の外に出た足の終値（12本以内）。損切り=反対側の最後の山・谷。
  出る:   損切りに触れる / 60分後 / 大引け（15:20の終値）。成績はR（往復0.1%込み）と%。
分けて見る: 三角の前の動き（寄り→1つ目の点）と同じ向きに抜けたか、寄りから始まる三角か、前場か後場か。
三井不動産8801は1つずつ時刻と向きを出す（ユーザーの手描きと照らす）。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from week_flow import UNIV
from weekend_1205 import AI8, COST, OUTS, dl5m, out, st, table

MULT = 2.5


def pivots(h: np.ndarray, l: np.ndarray, thr: np.ndarray):
    """ジグザグの山・谷。戻り値 [(種類 'H'/'L', 位置, 値段, 確定した位置)]。寄りの足の高安も最初の候補に入る"""
    piv = []
    mode, hi_i, lo_i = 0, 0, 0  # mode 1=上げ中(山を探す) -1=下げ中(谷を探す) 0=未定
    for j in range(1, len(h)):
        if mode == 0:
            if h[j] > h[hi_i]:
                hi_i = j
            if l[j] < l[lo_i]:
                lo_i = j
            if lo_i < j and h[j] - l[lo_i] >= thr[j] and lo_i <= hi_i:
                piv.append(("L", lo_i, l[lo_i], j)); mode = 1; hi_i = lo_i + int(np.argmax(h[lo_i:j + 1]))
            elif hi_i < j and h[hi_i] - l[j] >= thr[j]:
                piv.append(("H", hi_i, h[hi_i], j)); mode = -1; lo_i = hi_i + int(np.argmin(l[hi_i:j + 1]))
        elif mode == 1:
            if h[j] > h[hi_i]:
                hi_i = j
            elif h[hi_i] - l[j] >= thr[j]:
                piv.append(("H", hi_i, h[hi_i], j)); mode = -1; lo_i = hi_i + int(np.argmin(l[hi_i:j + 1]))
        else:
            if l[j] < l[lo_i]:
                lo_i = j
            elif h[j] - l[lo_i] >= thr[j]:
                piv.append(("L", lo_i, l[lo_i], j)); mode = 1; hi_i = lo_i + int(np.argmax(h[lo_i:j + 1]))
    return piv


def line(p1, p2):
    s = (p2[2] - p1[2]) / (p2[1] - p1[1])
    return lambda x: p1[2] + s * (x - p1[1]), s


def scan_day(g: pd.DataFrame, thr_day: np.ndarray):
    h, l, c = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy()
    t = g.t.to_numpy()
    piv = pivots(h, l, thr_day)
    ev = []
    used_until = -1
    for k in range(len(g) - 1):
        if k <= used_until:
            continue
        conf = [p for p in piv if p[3] <= k]
        if len(conf) < 4:
            continue
        last4 = conf[-4:]
        kinds = [p[0] for p in last4]
        if any(kinds[i] == kinds[i + 1] for i in range(3)):
            continue
        hs = [p for p in last4 if p[0] == "H"]
        ls = [p for p in last4 if p[0] == "L"]
        start = last4[0][1]
        if not (12 <= k - start <= 36):
            continue
        up, su = line(hs[0], hs[1])
        lo, sl = line(ls[0], ls[1])
        tol = thr_day[k] * 0.5
        mid = (up(k) + lo(k)) / 2
        if su > 0.0002 * mid or sl < -0.0002 * mid:  # 上の辺が上向き・下の辺が下向き（広がる）は三角でない
            continue
        w0, wk = up(start) - lo(start), up(k) - lo(k)
        if not (wk > 0 and wk < 0.7 * w0):
            continue
        seg = range(start, k + 1)
        if any(c[x] > up(x) + tol or c[x] < lo(x) - tol for x in seg):
            continue
        # 三角ができた。12本以内に終値で線の外に出たら入る
        for j in range(k + 1, min(k + 13, len(g))):
            if up(j) - lo(j) <= 0:
                break
            if c[j] > up(j) or c[j] < lo(j):
                side = 1 if c[j] > up(j) else -1
                stop = ls[-1][2] if side > 0 else hs[-1][2]
                risk = (c[j] - stop) * side
                if risk <= 0:
                    break
                res = {}
                for name, end in (("60分", min(j + 12, len(g) - 1)), ("引け", len(g) - 1)):
                    ex = c[end]
                    for x in range(j + 1, end + 1):
                        if (side > 0 and l[x] <= stop) or (side < 0 and h[x] >= stop):
                            ex = min(g.o.iloc[x], stop) if side > 0 else max(g.o.iloc[x], stop)
                            break
                    res[name] = ((ex - c[j]) * side - COST / 100 * c[j]) / risk
                    res[name + "%"] = (ex / c[j] - 1) * 100 * side - COST
                before = c[start] - g.o.iloc[0] if start > 0 else 0.0
                ev.append(dict(d=g.d.iloc[0], 形=t[start], 入り=t[j], 向き=side, 損切り幅=risk / c[j] * 100, j=j, start=start, stop=stop, entry=c[j],
                               同じ向き=(np.sign(before) == side) if before != 0 else None,
                               寄りから=start <= 2, 後場=t[j] >= "12:30", **res))
                used_until = j + 12
                break
        if used_until < k:
            used_until = k  # 同じ三角を1本ずつ何度も数えない
    return ev


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="大型108")
    a = ap.parse_args()
    codes = sorted(set(UNIV.get(a.universe, UNIV["大型108"])) | set(AI8) | {"8801"})
    d5 = dl5m(codes)
    allev = []
    for code, b in d5.items():
        rng = (b.h - b.l).rolling(60, min_periods=20).median().shift(1).to_numpy() * MULT
        b = b.assign(thr=rng)
        for d, g in b.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 40 or np.isnan(g.thr.iloc[0]):
                continue
            for e in scan_day(g, g.thr.to_numpy()):
                e["code"] = code
                allev.append(e)
    ev = pd.DataFrame(allev)
    days = sorted(ev.d.unique())
    out(f"## 山と谷を結ぶ三角（{ev.code.nunique()}銘柄・5分足{len(days)}日・揺れの幅=1本の値幅の中央値×{MULT}）")
    out(f"三角の抜けで入った回数 {len(ev)}（1銘柄1日あたり {len(ev) / max(len(d5) * len(days), 1):.2f}回）・損切り幅の中央値 {ev.損切り幅.median():.2f}%")

    def row(name, x):
        s60, sc = st(name, x["60分"], x.d), st(name, x["引け"], x.d)
        return {"組": name, "回数": s60.get("回数", 0), "60分R": s60.get("平均R"), "60分 日ごと t": f"{s60.get('日ごと平均R')} t{s60.get('t値')}",
                "60分 前/後": f"{s60.get('前半')}/{s60.get('後半')}", "60分 勝率%": s60.get("勝率%"),
                "引けR": sc.get("平均R"), "引け t": sc.get("t値"), "引け 前/後": f"{sc.get('前半')}/{sc.get('後半')}",
                "60分%": round(x["60分%"].mean(), 3) if len(x) else None}
    rows = [row("全部", ev), row("上抜け(買い)", ev[ev.向き > 0]), row("下抜け(売り)", ev[ev.向き < 0]),
            row("三角の前の動きと同じ向き", ev[ev.同じ向き == True]), row("前の動きと逆向き", ev[ev.同じ向き == False]),  # noqa: E712
            row("寄りから始まる三角", ev[ev.寄りから]), row("前場に入る", ev[~ev.後場]), row("後場に入る", ev[ev.後場]),
            row("AI半導体8", ev[ev.code.isin(AI8)]), row("三井不動産8801", ev[ev.code == "8801"])]
    table("三角の抜けに乗った成績（R=損切り幅、往復0.1%込み）", rows)
    m = ev[ev.code == "8801"].sort_values(["d", "入り"])
    table("三井不動産8801の三角（手描きと照らす用）", [
        {"日": r.d, "三角の始まり": r.形, "入り": r.入り, "向き": "上抜け" if r.向き > 0 else "下抜け",
         "60分R": round(r["60分"], 2), "引けR": round(r["引け"], 2)} for _, r in m.iterrows()])
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
