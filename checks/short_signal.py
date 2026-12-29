"""機関の空売り残高（空売りネットの履歴）とその後の株価を合わせて測る（12/30 ユーザー「その数字を元に株価がどう推移したかを検証して、信号が今何色かを点灯させたい」）。

データ: data/karauri_events.csv.gz（code,計算日,機関,割合,備考）。JPXの報告は0.5%以上だけなので、0.5%未満の報告は「その機関は外れた=0」とする。
合計=機関ごとの最新の割合の和を毎営業日つなぐ。
先読みを避ける: 計算日から公表まで約2営業日かかるので、計算日+3営業日の寄りで入る扱い（その前日の終値までの情報で判断）。
信号（その銘柄の状態）
  多さ  : 合計 0.5%未満=なし / 0.5〜3% / 3%以上
  増減  : 5営業日の差 +0.5pt以上=増 / -0.5pt以下=減(買い戻し) / それ以外=横ばい
出口: 入った日の寄り→引け（デイ）、5営業日後の終値、20営業日後の終値。同じ日の103銘柄の平均との差で比べる（相場全体の分を除く）。
期間: 2年より前 / 1〜2年前 / 直近1年。t値は日ごとの平均で出す。手数料0（国内株）。
注意: 今もJPXに報告が出ている銘柄だけで取ったので、上場廃止・空売りが消えた銘柄は抜ける（生き残りの偏り）。
"""
from __future__ import annotations
import argparse, math
import numpy as np, pandas as pd
from flag_break import download
from week_flow import OUT

END = pd.Timestamp("2026-12-29"); P1, P2 = END - pd.DateOffset(years=2), END - pd.DateOffset(years=1)
def period(d): return "直近1年" if d >= P2 else ("1〜2年前" if d >= P1 else "2年より前")

def totals(ev: pd.DataFrame, days: pd.DatetimeIndex) -> pd.Series:
    ev = ev.sort_values("calc"); st = {}; vals = {}
    for d, g in ev.groupby("calc"):
        for _, r in g.iterrows(): st[r.who] = r.ratio if r.ratio >= 0.005 else 0.0
        vals[d] = sum(st.values()) * 100
    s = pd.Series(vals); s.index = pd.to_datetime(s.index)
    return s.reindex(days.union(s.index)).ffill().reindex(days).fillna(0.0)

DAYN: dict = {}
def tstat(x: pd.Series, d: pd.Series, h: int = 1):
    """日ごとの平均で t値。h日持つ出口は重なりで t が膨らむので、h日おきの日だけで数える。"""
    keep = d.map(DAYN) % h == 0
    m = x[keep].groupby(d[keep]).mean()
    if len(m) < 3: return float("nan"), len(m)
    return m.mean() / (m.std(ddof=1) / math.sqrt(len(m))), len(m)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--universe", default=""); ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ev = pd.read_csv("data/karauri_events.csv.gz", names=["code", "calc", "who", "ratio", "note"], dtype={"code": str})
    ev["calc"] = pd.to_datetime(ev.calc, errors="coerce"); ev = ev.dropna(subset=["calc"])
    ev["who"] = ev.who.str.replace(r"\s+", "", regex=True)
    codes = sorted(ev.code.unique()); print("銘柄", len(codes), "報告", len(ev))
    px = download([c + ".T" for c in codes] + ["1306.T"], "1d", "max")
    tp = px.get("1306.T"); rows = []
    for c in codes:
        p = px.get(c + ".T")
        if p is None: continue
        p = p[p.index >= "2015-01-01"]
        if len(p) < 300: continue
        days = p.index
        tot = totals(ev[ev.code == c], days)
        f = pd.DataFrame({"tot": tot, "d5": tot - tot.shift(5)})
        # 計算日tの情報 → t+3営業日の寄りで入る
        o, cl = p.open, p.close
        e_o = o.shift(-3)
        f["oc"] = (cl.shift(-3) / e_o - 1) * 100
        f["r5"] = (cl.shift(-7) / e_o - 1) * 100
        f["r20"] = (cl.shift(-22) / e_o - 1) * 100
        if tp is not None:
            to, tc = tp.open.reindex(days), tp.close.reindex(days)
            f["toc"] = (tc.shift(-3) / to.shift(-3) - 1) * 100
            f["t5"] = (tc.shift(-7) / to.shift(-3) - 1) * 100
            f["t20"] = (tc.shift(-22) / to.shift(-3) - 1) * 100
        f["code"] = c; f["d"] = days
        rows.append(f.iloc[::1])
    a = pd.concat(rows).dropna(subset=["oc", "r5", "r20"])
    a["lvl"] = np.select([a.tot < 0.5, a.tot < 3], ["なし", "0.5〜3%"], "3%以上")
    a["chg"] = np.select([a.d5 >= 0.5, a.d5 <= -0.5], ["増", "減(買い戻し)"], "横ばい")
    # 分割などの値の飛び（yfinanceの未調整）を外す
    bad = (a.oc.abs() > 30) | (a.r5.abs() > 60) | (a.r20.abs() > 100)
    print("値の飛びで外した件数", int(bad.sum())); a = a[~bad].copy()
    # TOPIX(1306)は分割の飛びがあるので使わず、同じ日の103銘柄の平均との差にする（基準=0）
    for k, base in [("x_oc", "oc"), ("x5", "r5"), ("x20", "r20")]:
        a[k] = a[base] - a.groupby("d")[base].transform("mean")
    a["per"] = a.d.map(period)
    DAYN.update({d: i for i, d in enumerate(sorted(a.d.unique()))})
    out = []
    def add(name, g):
        r = {"信号": name, "件数": len(g), "日数": g.d.nunique()}
        for col, lab, h in [("oc", "当日寄→引", 1), ("x_oc", "当日 平均比", 1), ("x5", "5日 平均比", 5), ("x20", "20日 平均比", 20)]:
            t, _ = tstat(g[col], g.d, h); r[lab] = round(g[col].mean(), 3); r[lab + " t"] = round(t, 2)
        for per in ["2年より前", "1〜2年前", "直近1年"]:
            gg = g[g.per == per]; r[f"20日 {per}"] = round(gg.x20.mean(), 2) if len(gg) else None
        r["20日 最悪"] = round(g.x20.min(), 1); out.append(r)
    add("全部(基準)", a)
    for lv in ["なし", "0.5〜3%", "3%以上"]:
        add(f"{lv}", a[a.lvl == lv])
        for ch in ["増", "横ばい", "減(買い戻し)"]:
            add(f"{lv}×{ch}", a[(a.lvl == lv) & (a.chg == ch)])
    # 合計の上昇の大きさ（20営業日）
    a["d20"] = a.groupby("code").tot.diff(20)
    for lo, hi, n in [(2, 99, "20日で+2pt以上"), (-99, -2, "20日で-2pt以下")]:
        add(n, a[(a.d20 >= lo) & (a.d20 < hi)])
    res = pd.DataFrame(out); print(res.to_string(index=False))
    res.to_csv(OUT / "short_signal.csv", index=False)
    with open(OUT / "summary.md", "w") as fh: fh.write(res.to_markdown(index=False))

if __name__ == "__main__":
    main()
