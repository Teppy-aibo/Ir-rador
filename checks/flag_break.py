"""「強い上昇×弱い下落 → 戻りの下向きラインを確定足で上抜け」の順張り（12/1 ユーザーが紹介した X の手法）を測る。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

手法の4つの条件を、機械で次のように決める（買い。売りは値動きを上下反対にして同じ形を探す）。
  0 山と谷   : 前後2本より高い足の高値＝山、低い足の安値＝谷。山・谷は2本後に確定する（先読みなし）。
  1 強い上昇 : 直近 W 本の最高値 H0（山）と、その前 W 本の最安値 L0。上げ幅 H0−L0 が ATR(14) の4倍以上。
  1 弱い下落 : H0 からの押しの深さが上げ幅の半分以下、かつ 押しの速さ（1本あたり）が上げの速さの半分以下。
  2 ライン   : H0 と、その後の一番新しい山 H1（H0 より低い）を結んだ右下がりの線。途中で終値が線の上に出ていないこと。
  3 息切れ   : H0 の後の谷が2つ以上あり、最後の谷が1つ前の谷より高い（安値の切り上げ）。損切り＝最後の谷の安値。
  4 確定足   : 終値が線の上で確定した足（前の足は線の下） → 次の足の始値で入る。
出口: 損切り（最後の谷）に触れたら損切り（窓で越えたら始値）。比べる出口は2つ。
  T2  = 損切り または 2R の利確（どちらか先）／時間切れ
  持つ = 損切り または 時間切れ（手法の「スルスル伸びる」を見る）
  時間切れ: 5分足・15分足 = その日の大引け（夜は持たない）。60分足 = 12本後（約2日）の終値。
比べる形（条件を外すと成績がどう変わるか＝条件に意味があるかを見る）
  全部      = 上の条件すべて
  息切れなし = 3 を外す（損切りは H0 の後の最安値）
  強弱なし  = 1 を外す（ただの右下がりラインの上抜け）
1回の損益は R（損切り幅＝1R）と %（往復コスト0.1%込み）。損切り幅が0.15%未満・5%超の回は数えない。
1銘柄は同時に1回だけ。同じ日に何銘柄も出たら日ごとに平均して1回と数え t値を出す。前半／後半＝期間の真ん中で分ける。
"""

from __future__ import annotations

import argparse
import math
import os
import time

import numpy as np
import pandas as pd

from week_flow import COST, OUT, UNIV, prime_codes

TF = {  # 足: (Yahoo の interval, 期間, 見る本数 W, 夜は持たないか, 時間切れの本数)
    "5分足": ("5m", "60d", 60, True, None),
    "15分足": ("15m", "60d", 40, True, None),
    "60分足": ("60m", "730d", 40, False, 12),
}
K = 2


def download(symbols: list[str], interval: str, period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    out: dict[str, pd.DataFrame] = {}
    for n in range(0, len(symbols), 40):
        part = symbols[n:n + 40]
        df = None
        for attempt in range(3):
            try:
                df = yf.download(part, period=period, interval=interval, progress=False, auto_adjust=False,
                                 group_by="ticker", threads=True)
                break
            except Exception as e:  # noqa: BLE001
                print(f"取得失敗（{attempt + 1}回目）: {e}")
                time.sleep(10)
        if df is None:
            continue
        for s in part:
            if s not in df.columns.get_level_values(0):
                continue
            one = df[s][["Open", "High", "Low", "Close", "Volume"]].dropna()
            one = one[(one["Open"] > 0) & (one["Close"] > 0)]
            if len(one) < 200:
                continue
            idx = pd.to_datetime(one.index)
            idx = idx.tz_convert("Asia/Tokyo") if idx.tz is not None else idx.tz_localize("UTC").tz_convert("Asia/Tokyo")
            one.index = idx.tz_localize(None)
            out[s] = one.rename(columns=str.lower)
        time.sleep(2)
    return out


def atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return pd.Series(tr).rolling(n).mean().to_numpy()


def scan(o, h, l, c, day, W, intraday, hold_n, variant):
    """値動き（買いの向き）から合図を探して、2つの出口の結果を返す。"""
    n = len(c)
    a = atr(h, l, c)
    is_ph = np.zeros(n, bool)
    is_pl = np.zeros(n, bool)
    for j in range(K, n - K):
        w = slice(j - K, j + K + 1)
        is_ph[j] = h[j] == h[w].max()
        is_pl[j] = l[j] == l[w].min()
    last_bar_of_day = np.r_[day[1:] != day[:-1], True]
    rows = []
    i = 2 * W
    while i < n - 1:
        ok = False
        hi_win = h[i - W + 1:i + 1]
        h0 = i - W + 1 + int(np.argmax(hi_win))
        if is_ph[h0] and h0 <= i - 3 and h0 + K <= i and not np.isnan(a[h0]):
            H0 = h[h0]
            l0 = h0 - W + int(np.argmin(l[h0 - W:h0 + 1]))
            L0 = l[l0]
            rise, n_up = H0 - L0, max(h0 - l0, 1)
            after = slice(h0 + 1, i + 1)
            mpos = h0 + 1 + int(np.argmin(l[after]))
            pull = H0 - l[mpos]
            strong = rise >= 4 * a[h0] and pull <= 0.5 * rise and pull >= a[h0] and \
                (pull / max(mpos - h0, 1)) <= 0.5 * (rise / n_up)
            phs = [j for j in range(h0 + 1, i - K + 1) if is_ph[j] and h[j] < H0]
            pls = [j for j in range(h0 + 1, i - K + 1) if is_pl[j]]
            if phs:
                j1 = phs[-1]
                slope = (h[j1] - H0) / (j1 - h0)
                line = lambda t: H0 + slope * (t - h0)  # noqa: E731
                clean = slope < 0 and all(c[t] <= line(t) for t in range(h0 + 1, i))
                hl = len(pls) >= 2 and l[pls[-1]] > l[pls[-2]]
                stop = l[pls[-1]] if (variant != "息切れなし" and pls) else l[mpos]
                cond = clean and c[i] > line(i) and c[i - 1] <= line(i - 1)
                if variant == "全部":
                    cond = cond and strong and hl
                elif variant == "息切れなし":
                    cond = cond and strong
                ok = cond
        if ok and intraday and (last_bar_of_day[i] or day[i + 1] != day[i]):
            ok = False   # 夜をまたぐ入りはしない
        if not ok:
            i += 1
            continue
        e = o[i + 1]
        risk = (e - stop) / abs(e) * 100
        if not (0.15 <= risk <= 5):
            i += 1
            continue
        res = {}
        end_i = i + 1
        for mode in ("T2", "持つ"):
            tgt = e + 2 * (e - stop)
            x = None
            t = i + 1
            while t < n:
                if l[t] <= stop:
                    x = min(o[t], stop) if t > i + 1 else min(e, stop) if o[t] <= stop else stop
                    break
                if mode == "T2" and h[t] >= tgt:
                    x = max(o[t], tgt) if t > i + 1 else tgt
                    break
                if intraday and last_bar_of_day[t]:
                    x = c[t]
                    break
                if not intraday and t - (i + 1) + 1 >= hold_n:
                    x = c[t]
                    break
                t += 1
            if x is None:
                x, t = c[n - 1], n - 1
            pct = (x - e) / abs(e) * 100 - COST
            res[mode] = (pct, pct / risk)
            end_i = max(end_i, t)
        rows.append(dict(i=i, risk=round(risk, 3), **{f"{m}_pct": round(v[0], 3) for m, v in res.items()},
                         **{f"{m}_R": round(v[1], 3) for m, v in res.items()}))
        i = end_i + 1
    return rows


def stats(x: pd.DataFrame, col: str, split) -> dict:
    r, d = x[col], x["d"]
    byday = r.groupby(d).mean()
    n, m = len(byday), byday.mean()
    sd = byday.std(ddof=1) if n > 1 else 0
    t = m / (sd / math.sqrt(n)) if sd and n > 1 else 0
    e, la = byday[byday.index < split].mean(), byday[byday.index >= split].mean()
    ok = e > 0 and la > 0
    judge = "件数不足" if n < 20 else ("◎ 合格候補" if t >= 2 and ok else ("△ 要観察" if t >= 1.5 and ok else "× 優位性なし"))
    return dict(回数=len(r), 日数=n, 平均R=round(r.mean(), 3), 日ごと平均R=round(m, 3), 勝率=round((r > 0).mean() * 100),
                t値=round(t, 2), 前半=None if math.isnan(e) else round(e, 3), 後半=None if math.isnan(la) else round(la, 3), 判定=judge)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="AI半導体")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    OUT.mkdir(parents=True, exist_ok=True)
    md = [f"## 強い上昇×弱い下落のライン抜け（{a.universe}）\n\n損益は R（損切り幅=1R、往復コスト0.1%込み）。T2=2Rで利確、持つ=損切りか時間切れまで。\n"]
    allrows = []
    for tf, (iv, per, W, intraday, hold_n) in TF.items():
        data = download([f"{c}.T" for c in codes], iv, per)
        if not data:
            md.append(f"### {tf}: データが取れず\n")
            continue
        span = (min(b.index.min() for b in data.values()), max(b.index.max() for b in data.values()))
        print(tf, "取れた銘柄", len(data), span)
        for s, b in data.items():
            day = b.index.normalize().to_numpy()
            for side in ("買い", "売り"):
                sg = 1 if side == "買い" else -1
                if sg == 1:
                    o, h, l, c = (b[k].to_numpy(float) for k in ("open", "high", "low", "close"))
                else:
                    o, h, l, c = (-b["open"].to_numpy(float), -b["low"].to_numpy(float),
                                  -b["high"].to_numpy(float), -b["close"].to_numpy(float))
                for variant in ("全部", "息切れなし", "強弱なし"):
                    for r in scan(o, h, l, c, day, W, intraday, hold_n, variant):
                        r.update(tf=tf, code=s.replace(".T", ""), side=side, variant=variant,
                                 t=b.index[r.pop("i")], d=pd.Timestamp(day[0]))
                        r["d"] = r["t"].normalize()
                        allrows.append(r)
        ev = pd.DataFrame([r for r in allrows if r["tf"] == tf])
        if ev.empty:
            md.append(f"### {tf}: 合図なし\n")
            continue
        split = ev["d"].min() + (ev["d"].max() - ev["d"].min()) / 2
        tab = []
        for side in ("買い", "売り"):
            for variant in ("全部", "息切れなし", "強弱なし"):
                x = ev[(ev["side"] == side) & (ev["variant"] == variant)]
                if x.empty:
                    continue
                for mode in ("T2", "持つ"):
                    tab.append(dict(向き=side, 形=variant, 出口=mode, 損切り幅平均pct=round(x["risk"].mean(), 2),
                                    **stats(x, f"{mode}_R", split)))
        t = pd.DataFrame(tab)
        md.append(f"### {tf}（{len(data)}銘柄、{span[0].date()}〜{span[1].date()}、前後半の境 {split.date()}）\n\n" + t.to_markdown(index=False) + "\n")
    pd.DataFrame(allrows).to_csv(OUT / "flag_break_events.csv", index=False)
    text = "\n".join(md)
    print(text)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
