"""H2（決算の窓スイング）に新しい条件を足すと良くなるかを測る（12/20 ユーザー「機械的に買うだけでなく条件を加えて精度を上げられないか」）。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary とログ。

決算の日付はここでは取れないので、決算の時期（1/22〜2/16・4/22〜5/17・7/22〜8/16・10/22〜11/16）の窓で代用する。
→ 決算以外の窓も混ざる。比べるのは「同じ集まりの中で、決め事を変えたら良くなるか」。

合図（今のA判定と同じ形）: 窓+5%以上・出来高20日平均の2〜10倍・売買代金20日平均5億以上・引け位置0.7以上・損切り幅1.5〜8%
今の決め事(基本): 翌朝の寄りで買い、終値で合図の日の安値割れ→翌朝の寄りで売り、20営業日目の引けで手じまい。コスト0.1%。
1R = 入り値 − 合図の日の安値。

比べる案（すべて新しい案。11/27〜11/29に試した 降り方・件数上限・点数・TOPIX売り とは別）:
 出1 TOPIX(1306)が25日線を下に割った日 → 翌朝の寄りで全部売る
 出2 TOPIX(1306)が入りから-3% → 翌朝の寄りで売る
 出3 +1R乗ったら(終値)損切りを建値へ
 出4 +2R乗ったら(終値)損切りを+1Rへ（伸ばしつつ利益を守る）
 入1 翌日の引けが合図の日の終値以上なら、その引けで買う（下がったら入らない）
 入2 3日以内に合図の日の値幅の半値まで押したら買う（指値）
 入3 翌日の寄りが合図の日の終値より+2%以上高ければ入らない（寄りで飛びつかない）
 ふるい: TOPIXが25日線の上の日だけ／下の日だけ（入る日の地合い）
"""
from __future__ import annotations

import argparse
import datetime as dt
import os

import numpy as np
import pandas as pd

from week_flow import UNIV, download, prime_codes

COST = 0.1
HOLD = 20
WINDOWS = [((1, 22), (2, 16)), ((4, 22), (5, 17)), ((7, 22), (8, 16)), ((10, 22), (11, 16))]


def in_window(d: pd.Timestamp) -> bool:
    md = (d.month, d.day)
    return any(a <= md <= b for a, b in WINDOWS)


def events(code: str, b: pd.DataFrame) -> list[int]:
    o, h, l, c, v = (b[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume"))
    v20 = pd.Series(v).rolling(20).mean().shift(1).to_numpy()
    val20 = pd.Series(c * v).rolling(20).mean().shift(1).to_numpy()
    out = []
    for t in range(21, len(b) - 1):
        if not in_window(b.index[t]):
            continue
        if o[t] < c[t - 1] * 1.05 or not v20[t] > 0:
            continue
        vx = v[t] / v20[t]
        if not (2 <= vx < 10) or val20[t] < 5e8:
            continue
        rng = h[t] - l[t]
        if rng <= 0 or (c[t] - l[t]) / rng < 0.7:
            continue
        risk = (c[t] - l[t]) / c[t]
        if not (0.015 <= risk <= 0.08):
            continue
        out.append(t)
    return out


def simulate(b, t, tp, variant):
    """1件の売買。戻り値 (入り日, 出日, R, 戻り%) か None（入らない）"""
    o, h, l, c = (b[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    n = len(c)
    stop = l[t]
    # --- 入り ---
    if variant == "入1":
        if t + 1 >= n or c[t + 1] < c[t]:
            return None
        ei, e = t + 1, c[t + 1]
        first = t + 2
    elif variant == "入2":
        lim = (c[t] + l[t]) / 2
        ei = None
        for j in range(t + 1, min(t + 4, n)):
            if c[j - 1] < stop:  # 前日の終値で損切りの合図が出ていたら入らない
                return None
            if l[j] <= lim:
                ei, e = j, min(o[j], lim)
                break
        if ei is None:
            return None
        first = ei  # 入った日の終値から判定（入った日の中の動きは日足で分からない）
    elif variant == "入3":
        if t + 1 >= n or o[t + 1] >= c[t] * 1.02:
            return None
        ei, e, first = t + 1, o[t + 1], t + 1
    else:
        if t + 1 >= n:
            return None
        ei, e, first = t + 1, o[t + 1], t + 1
    if e <= stop:
        return None
    risk = max(e - stop, e * 0.015)  # 寄りが安値のすぐ上だと R が巨大になる罠（11/27）を防ぐ: 1R は最低でも入り値の1.5%
    end = min(ei + HOLD - 1, n - 1)
    if end <= ei and variant != "入1":
        return None
    cur_stop = stop
    tpc = tp["close"].reindex(b.index).to_numpy(float)
    tma = tp["close"].rolling(25).mean().reindex(b.index).to_numpy(float)
    t_entry = tpc[ei]
    px = None
    for j in range(first, end + 1):
        exit_next = False
        if c[j] < cur_stop:
            exit_next = True
        if variant == "出1" and j > 0 and tpc[j] < tma[j] and tpc[j - 1] >= tma[j - 1]:
            exit_next = True
        if variant == "出2" and tpc[j] <= t_entry * 0.97:
            exit_next = True
        if variant == "出3" and c[j] >= e + risk:
            cur_stop = max(cur_stop, e)
        if variant == "出4" and c[j] >= e + 2 * risk:
            cur_stop = max(cur_stop, e + risk)
        if exit_next:
            if j + 1 < n:
                px, xi = o[j + 1], j + 1
            else:
                px, xi = c[j], j
            break
    if px is None:
        if end - ei < HOLD - 1:  # まだ20日たっていない（データの最後）
            return None
        px, xi = c[end], end
    ret = (px / e - 1) * 100 - COST
    r = (px - e - e * COST / 100) / risk
    return b.index[ei], b.index[xi], r, ret


def summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return dict(件数=0)
    s = df.sort_values("exit")
    cum = s["R"].cumsum()
    dd = float((cum - cum.cummax()).min())
    yrs = s.groupby(s["entry"].dt.year)["R"].mean()
    first = s[s["entry"] < "2024-01-01"]["R"].mean()
    last = s[s["entry"] >= "2024-01-01"]["R"].mean()
    return dict(件数=len(s), 平均R=round(s["R"].mean(), 3), 勝率=round((s["R"] > 0).mean() * 100, 1),
                合計R=round(s["R"].sum(), 1), 最大の下げR=round(dd, 1),
                合計と下げの比=round(s["R"].sum() / -dd, 2) if dd < 0 else np.nan,
                前半=round(first, 3), 後半2024以降=round(last, 3),
                直近1年=round(s[s["entry"] >= s["entry"].max() - pd.Timedelta(days=365)]["R"].mean(), 3),
                プラスの年=f"{int((yrs > 0).sum())}/{len(yrs)}", 平均pct=round(s["ret"].mean(), 2),
                負けの平均R=round(s[s["R"] <= 0]["R"].mean(), 2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="プライム")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    data = download(["1306.T"] + [f"{x}.T" for x in codes], "6y")
    tp = data.pop("1306.T")
    tp_up = (tp["close"] > tp["close"].rolling(25).mean())
    variants = ["基本", "出1", "出2", "出3", "出4", "入1", "入2", "入3"]
    rows = {k: [] for k in variants + ["ふるい:TOPIX25日線の上", "ふるい:TOPIX25日線の下"]}
    nev = 0
    for sym, b in data.items():
        for t in events(sym, b):
            nev += 1
            up = bool(tp_up.reindex([b.index[t]]).fillna(False).iloc[0])
            for k in variants:
                res = simulate(b, t, tp, k)
                if res:
                    ent, ex, r, ret = res
                    row = dict(code=sym, sig=b.index[t], entry=ent, exit=ex, R=r, ret=ret)
                    rows[k].append(row)
                    if k == "基本":
                        rows["ふるい:TOPIX25日線の上" if up else "ふるい:TOPIX25日線の下"].append(row)
    table = pd.DataFrame({k: summary(pd.DataFrame(v)) for k, v in rows.items()}).T
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(f"合図 {nev} 件（{len(data)} 銘柄）")
    print(table.to_string())
    out = os.environ.get("OUT_DIR", "out")
    os.makedirs(out, exist_ok=True)
    table.to_csv(f"{out}/h2_variants.csv", encoding="utf-8-sig")
    pd.DataFrame(rows["基本"]).to_csv(f"{out}/h2_base_trades.csv", index=False, encoding="utf-8-sig")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write(f"## H2 の条件の比べ（合図 {nev} 件）\n\n```\n{table.to_string()}\n```\n")


if __name__ == "__main__":
    main()
