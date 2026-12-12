"""スイングの紙トレード（12/12 開始）。heavy-check から毎日動かす。状態は持たず、毎回 START からやり直して計算する。
合図は日経平均（^N225）の終値で判定し、売買は日経平均ETF（1321）の終値で記録する。
 S4: 日経が20日前の終値から-12%以下 → その日の引けで買う
 S3: 前週金曜→火曜の終値で-2〜-4% → 水曜の引けで買う
 12/12 実弾に決定（1R=5万円＝約62万円分）。合図は引けの後にわかるので、実際の売買に合わせて
 買い=合図の翌営業日の引け、出口=買ってから20営業日後の引け、または終値が買値の-8%以下になった翌営業日の引け（損切り）。
 同じ合図の持ち中に出た合図は数えない。1R = -8%（手数料0.1%込みで R に直す）。
"""
from __future__ import annotations

import argparse
import os

import pandas as pd

from swing_verify import idx, signals

START = pd.Timestamp("2025-01-01")  # TEST
HOLD, STOP, COST = 20, 8.0, 0.1


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--universe", default=""); ap.add_argument("--start", default="")
    a = ap.parse_args()
    start = pd.Timestamp(a.start) if a.start else START
    nk = idx("^N225", "2y"); etf = idx("1321.T", "2y")
    common = nk.index.intersection(etf.index)
    nk, etf = nk.reindex(common), etf.reindex(common)
    sig = signals(nk)
    names = {"S4 20日-12%以下": "S4（20日で-12%以下）", "S3 月火-2〜-4%": "S3（月火で-2〜-4%）"}
    lines = []
    last = common[-1]
    r20 = (nk.iloc[-1] / nk.iloc[-21] - 1) * 100
    lines.append(f"最新 {last.date()} 日経 {nk.iloc[-1]:,.0f}（20日前比 {r20:+.1f}%、S4は-12%以下）／1321 {etf.iloc[-1]:,.0f}")
    total_r, n_closed = 0.0, 0
    for key, label in names.items():
        m = sig[key].fillna(False)
        i, n_ = 0, len(common)
        pos = [k for k in range(n_) if m.iloc[k] and common[k] >= start]
        busy_until = -1
        for p in pos:
            if p <= busy_until or p + 1 > n_ - 1:
                continue
            sigd = common[p]; p = p + 1  # 翌営業日の引けで買う
            buy = etf.iloc[p]; e = None; hit = None
            for j in range(p + 1, min(p + HOLD, n_ - 1) + 1):
                if etf.iloc[j] <= buy * (1 - STOP / 100):
                    hit = j; break
            if hit is not None and hit + 1 <= n_ - 1:
                e = hit + 1; reason = "損切り（前日終値-8%割れ）"
            elif hit is not None:
                lines.append(f"損切りの合図 {label}: {common[hit].date()} 終値 {etf.iloc[hit]:,.0f} が損切り {buy * (1 - STOP / 100):,.0f} 以下 → 明日の引けで売る")
                busy_until = n_
                continue
            if e is None and p + HOLD <= n_ - 1:
                e = p + HOLD; reason = "20日"
            if e is None and p + HOLD == n_:
                lines.append(f"手じまい予定 {label}: 明日が20日目 → 明日の引けで売る")
            if e is None:
                cur = (etf.iloc[-1] / buy - 1) * 100
                lines.append(f"保有中 {label}: {common[p].date()} 買い {buy:,.0f} → 今 {etf.iloc[-1]:,.0f}（{cur:+.2f}%、{n_ - 1 - p}/{HOLD}日目、損切り {buy * (1 - STOP / 100):,.0f}）")
                busy_until = n_
            else:
                pct = (etf.iloc[e] / buy - 1) * 100 - COST
                r = pct / STOP; total_r += r; n_closed += 1
                lines.append(f"決済 {label}: {common[p].date()} 買い {buy:,.0f} → {common[e].date()} {reason} {etf.iloc[e]:,.0f}（{pct:+.2f}%＝{r:+.2f}R）")
                busy_until = e
        if m.iloc[-1] and common[-1] >= start and busy_until < n_ - 1:
            lines.append(f"今日の合図あり: {label} → 明日の引けで1321を約62万円分買う（損切り 買値-8%の終値割れ、20日で手じまい）")
    lines.append(f"累計 決済{n_closed}回 計{total_r:+.2f}R（開始 {start.date()}）")
    print("\n".join("SWING| " + x for x in lines))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
