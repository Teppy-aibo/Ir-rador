"""シンデン・ハイテックス(3131) と SKハイニックスの連動を測る（12/4 ユーザー依頼「アメリカのSKとの連動も見たい」）。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

連動先は理屈で先に決める（後付けで探さない）:
  SKハイニックス 米国上場(SKHY) … 東京の朝の前に引けている＝前夜の値として使える
  SKハイニックス 韓国(000660.KS) … 東京と同じ時間に取引。前日の値（前夜）と、同じ日の値（同時に動くか）を両方見る
  マイクロン(MU) … 米国のメモリー大手。SKHYの履歴が短いときの代わり
  SOX … 半導体全体
出すもの:
  1) 相関: 前夜の連動先の騰落 と シンデンの 窓（前日終値→寄り）・寄り→引け・前日比
  2) 前夜に連動先が大きく動いた日（過去250日の上位・下位10%、先読みなし）の 窓 と 寄り→引け（コスト前）
     判定は linkage.py と同じ: t±2 以上・前半(〜2023)/後半(2024〜)とも同じ向き・平均の絶対値0.3%以上で「朝の寄りで入れる」候補
  3) シンデンの値幅・売買代金（直近1年）
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from linkage import band, driver_move, prev_night
from week_flow import OUT, download, stats

TARGET = ("3131.T", "シンデン")
DRIVERS = [("SKHY", "SKハイニックス(米)"), ("000660.KS", "SKハイニックス(韓)"), ("MU", "マイクロン"), ("^SOX", "SOX")]


def tbl(x: pd.DataFrame) -> str:
    cols = list(x.columns)
    s = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for _, r in x.fillna("").iterrows():
        s += "| " + " | ".join(str(r[c]) for c in cols) + " |\n"
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="", help="使わない（heavy-check の入力に合わせるだけ）")
    ap.add_argument("--period", default="6y")
    a = ap.parse_args()
    syms = [TARGET[0]] + [d for d, _ in DRIVERS]
    data = {}
    for s in syms:  # 1つずつ取る（取れない記号があっても止めない）
        data.update(download([s], a.period))
    if TARGET[0] not in data:
        raise SystemExit("シンデン(3131)が取れませんでした")
    b = data[TARGET[0]]
    days = b.index
    d = pd.Series(days, index=days)
    gap = (b["open"] / b["close"].shift(1) - 1) * 100
    oc = (b["close"] / b["open"] - 1) * 100
    cc = b["close"].pct_change() * 100
    ok = (gap.abs() < 30) & (oc.abs() < 30) & gap.notna() & oc.notna()

    last = b[b.index >= b.index[-1] - pd.Timedelta(days=365)]
    rng = ((last["high"] - last["low"]) / last["close"].shift(1) * 100).mean()
    tv = (last["close"] * last["volume"]).mean() / 1e8
    info = f"シンデン(3131): データ {days[0].date()}〜{days[-1].date()}（{len(days)}日）、直近1年の値幅 {rng:.2f}%、売買代金 {tv:.1f}億円/日"

    corr_rows, ev_rows, best = [], [], []
    for sym, name in DRIVERS:
        if sym not in data:
            corr_rows.append(dict(連動先=name, 期間="取れず"))
            continue
        c = data[sym]["close"]
        mv = prev_night(driver_move(c, False), days)
        span = f"{c.index[0].date()}〜（{len(c)}日）"
        row = dict(連動先=name, 期間=span)
        for lab, y in (("窓", gap), ("寄り→引け", oc), ("前日比", cc)):
            z = pd.concat([mv, y], axis=1)[ok].dropna()
            row[f"前夜×{lab}"] = round(z.corr().iloc[0, 1], 2) if len(z) > 30 else None
        if sym.endswith(".KS"):  # 同じ日の韓国と東京（同時に動くか。朝の読みには使えない）
            same = c.pct_change().mul(100).reindex(days)
            z = pd.concat([same, cc], axis=1).dropna()
            row["同じ日×前日比"] = round(z.corr().iloc[0, 1], 2) if len(z) > 30 else None
        row["日数"] = int(pd.concat([mv, gap], axis=1)[ok].dropna().shape[0])
        corr_rows.append(row)

        bd = band(mv)
        for label, m in (("大きく上げた夜", bd == 1), ("大きく下げた夜", bd == -1)):
            m = m & ok
            st = stats(oc[m], d[m])  # コスト前
            ev_rows.append(dict(連動先=name, 夜=label, 窓の平均=round(gap[m].mean(), 2) if m.any() else None,
                                **{f"寄り→引け_{k}": v for k, v in st.items()}))
            t, e, l = st.get("t値", 0), st.get("前半"), st.get("後半")
            if st.get("日数", 0) >= 20 and e is not None and l is not None and abs(t) >= 2 and abs(st["日ごと平均"]) >= 0.3 \
                    and np.sign(e) == np.sign(l) == np.sign(t):
                side = "寄りで買い" if t > 0 else "寄りで売り"
                best.append(f"{name}{label[:4]}→{side} {st['日ごと平均']:+.2f}%（t{t:+.1f}）")

    cf, ef = pd.DataFrame(corr_rows), pd.DataFrame(ev_rows)
    OUT.mkdir(parents=True, exist_ok=True)
    cf.to_csv(OUT / "shinden_corr.csv", index=False, encoding="utf-8-sig")
    ef.to_csv(OUT / "shinden_nights.csv", index=False, encoding="utf-8-sig")
    md = (f"## シンデン(3131) × SKハイニックスの連動\n\n{info}\n\n朝に取れる読み: {'／'.join(best) if best else 'なし（窓で織り込み済み、または件数不足）'}\n\n"
          "### 相関（前夜の連動先の騰落と）\n" + tbl(cf) + "\n### 前夜に大きく動いた日（寄り→引けはコスト前）\n" + tbl(ef))
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")


if __name__ == "__main__":
    main()
