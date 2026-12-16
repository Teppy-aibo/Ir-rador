"""外の材料（前夜の米金利・原油・ドル円・銅・SOX・S&P500）が大きく動いた翌朝、東証17業種のどこに資金が動くかを測る。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

先に決めた測り方（結果を見て変えない）:
  業種 = 業種ETF 1617〜1633（Yahoo 日足・取れる期間すべて、全業種そろう2015/7から）。その日に出来高0の業種は使わない。
  外の材料と「前夜」= 東京の日付 d より前の最後の取引日の騰落（米10年金利だけは差＝%ポイント）。
    ^TNX 米10年金利 / CL=F 原油WTI / JPY=X ドル円 / HG=F 銅 / ^SOX 半導体 / ^GSPC S&P500
  大きく動いた夜 = その材料の過去250日の騰落の上位10%・下位10%（毎日その時点までの値で決める＝先読みなし）。
  業種の動きは「相対」= その業種 − 17業種の平均（相場全体の上げ下げを除く）。
    窓 = 前日終値→寄り、寄り→引け = その日の寄り→引け、その後4日 = その日の引け→4営業日後の引け。
  見るもの:
    1) 窓: どの業種に資金が向かうか（説明。ここは当たって当然で、取れるかは別）。
    2) 寄り→引け・その後4日: 寄りで織り込み切らずに続くか・戻るか（ここが取れるかどうか）。
  候補の条件: 回数30回以上、|t値|2以上、前半・後半（日付で半分）とも同じ向き。
  組み合わせが多い（6材料×2向き×17業種）ので、偶然でも5%ほどは条件に入る。その数と比べて多いかも出す。
"""

from __future__ import annotations

import argparse
import math
import os

import numpy as np
import pandas as pd

from linkage import band, prev_night
from week_flow import OUT, download

SECTORS = {
    "1617": "食品", "1618": "エネルギー資源", "1619": "建設・資材", "1620": "素材・化学", "1621": "医薬品",
    "1622": "自動車・輸送機", "1623": "鉄鋼・非鉄", "1624": "機械", "1625": "電機・精密", "1626": "情報通信・サービス",
    "1627": "電力・ガス", "1628": "運輸・物流", "1629": "商社・卸売", "1630": "小売", "1631": "銀行",
    "1632": "金融（除く銀行）", "1633": "不動産",
}
DRIVERS = [("^TNX", "米10年金利", True), ("CL=F", "原油", False), ("JPY=X", "ドル円", False),
           ("HG=F", "銅", False), ("^SOX", "SOX", False), ("^GSPC", "S&P500", False)]
# 業種ETFの寄り値は売買が薄く遅れることがあるので、大型株3銘柄ずつの平均でも確かめる（--universe 大型108 で切り替え）
BASKETS = {
    "1617": ["2914", "2502", "2802"], "1618": ["1605", "5020", "5019"], "1619": ["1801", "1812", "5201"],
    "1620": ["4063", "4452", "3407"], "1621": ["4502", "4568", "4519"], "1622": ["7203", "7267", "6902"],
    "1623": ["5401", "5713", "5802"], "1624": ["6301", "6367", "7011"], "1625": ["6758", "6501", "8035"],
    "1626": ["9432", "9433", "9984"], "1627": ["9501", "9503", "9531"], "1628": ["9020", "9022", "9101"],
    "1629": ["8058", "8031", "8001"], "1630": ["9983", "3382", "8267"], "1631": ["8306", "8316", "8411"],
    "1632": ["8766", "8591", "8604"], "1633": ["8801", "8802", "8830"],
}
OUTS = [("gap", "窓"), ("oc", "寄り→引け"), ("post", "その後4日")]


def t_of(x: pd.Series) -> float:
    x = x.dropna()
    if len(x) < 3 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    a = ap.parse_args()
    use_stocks = a.universe == "大型108"
    OUT.mkdir(parents=True, exist_ok=True)
    if use_stocks:
        members = sorted({m for v in BASKETS.values() for m in v})
        syms = [f"{m}.T" for m in members] + [d for d, _, _ in DRIVERS]
    else:
        syms = [f"{c}.T" for c in SECTORS] + [d for d, _, _ in DRIVERS]
    data = download(syms, "max")
    for s in syms:
        if s not in data:
            data.update(download([s], "max"))
    miss = [s for s in syms if s not in data]
    if miss:
        print("取れなかった記号:", miss)

    def frames(codes):
        ok = [k for k in codes if f"{k}.T" in data]
        g = lambda col: pd.DataFrame({k: data[f"{k}.T"][col] for k in ok})  # noqa: E731
        return g("open"), g("close"), g("volume")

    def outcomes(o, c, v):
        gap = (o / c.shift(1) - 1) * 100
        oc = (c / o - 1) * 100
        post = (c.shift(-4) / c - 1) * 100
        bad = (gap.abs() > 15) | (oc.abs() > 15) | (post.abs() > 30)  # 分割・値の誤り
        t = v > 0
        return gap.where(t & ~bad), oc.where(t & ~bad), post.where(~bad)

    if use_stocks:
        o, c, v = frames(sorted({m for vv in BASKETS.values() for m in vv}))
        c = c.loc["2009-01-01":]
        o, v = o.reindex(c.index), v.reindex(c.index)
        g_, oc_, p_ = outcomes(o, c, v)
        sec = {}
        for name, x in (("gap", g_), ("oc", oc_), ("post", p_)):
            sec[name] = pd.DataFrame({k: x[[m for m in BASKETS[k] if m in x]].mean(axis=1) for k in SECTORS})
        print("大型株3銘柄ずつの平均で業種を作る:", {SECTORS[k]: BASKETS[k] for k in SECTORS})
    else:
        o, c, v = frames(list(SECTORS))
        start = c.apply(lambda s: s.first_valid_index()).max()
        o, c, v = o.loc[start:], c.loc[start:], v.loc[start:]
        g_, oc_, p_ = outcomes(o, c, v)
        sec = {"gap": g_, "oc": oc_, "post": p_}
    res = {k: x.sub(x.mean(axis=1), axis=0) for k, x in sec.items()}
    c = sec["oc"]
    days = c.index
    split = days[len(days) // 2]
    print(f"期間 {days[0].date()}〜{days[-1].date()}、前半/後半の境 {split.date()}")

    rows = []
    for dsym, dname, diff in DRIVERS:
        if dsym not in data:
            continue
        cl = data[dsym]["close"]
        mv = (cl.diff() if diff else cl.pct_change() * 100)
        mvn = prev_night(mv, days)
        bd = band(mvn)
        for sign, lab in ((1, "大きく上げた夜"), (-1, "大きく下げた夜")):
            m = bd == sign
            for code, sname in SECTORS.items():
                if code not in c:
                    continue
                row = dict(材料=dname, 夜=lab, 業種=sname, 材料の平均=round(mvn[m].mean(), 3))
                for k, kl in OUTS:
                    x = res[k][code][m].dropna()
                    e, l = x[x.index < split], x[x.index >= split]
                    row[f"{kl}_回数"] = len(x)
                    row[f"{kl}_平均"] = round(x.mean(), 3)
                    row[f"{kl}_t"] = round(t_of(x), 2)
                    row[f"{kl}_前半"] = round(e.mean(), 3)
                    row[f"{kl}_後半"] = round(l.mean(), 3)
                    row[f"{kl}_候補"] = bool(len(x) >= 30 and abs(row[f"{kl}_t"]) >= 2 and
                                           np.sign(e.mean()) == np.sign(l.mean()) == np.sign(x.mean()))
                rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "sector_drivers.csv", index=False, encoding="utf-8-sig")

    lines = ["# 外の材料が大きく動いた翌朝の17業種（相対=業種−17業種平均、%）", "",
             f"期間 {days[0].date()}〜{days[-1].date()}。大きく動いた夜=過去250日の上位・下位10%。候補=回数30以上・|t|2以上・前後半とも同じ向き。", ""]
    n_all = len(df)
    lines.append(f"## 候補の数（何も無くても偶然で各列 {n_all * 0.05:.0f}個前後は入る）")
    lines.append("")
    lines.append("| 見るもの | 候補の数 / 組み合わせ |")
    lines.append("|---|---|")
    for _, kl in OUTS:
        lines.append(f"| {kl} | {int(df[f'{kl}_候補'].sum())} / {n_all} |")
    lines.append("")
    for dname in df["材料"].unique():
        for lab in ("大きく上げた夜", "大きく下げた夜"):
            x = df[(df["材料"] == dname) & (df["夜"] == lab)].sort_values("窓_平均", ascending=False)
            if x.empty:
                continue
            lines.append(f"## {dname} が{lab}（平均 {x['材料の平均'].iloc[0]}、{int(x['窓_回数'].max())}回）")
            lines.append("")
            lines.append("| 業種 | 窓 | t | 寄り→引け | t | 前/後 | その後4日 | t | 前/後 |")
            lines.append("|---|---|---|---|---|---|---|---|---|")
            for _, r in x.iterrows():
                mark = lambda k: "◎" if r[f"{k}_候補"] else ""  # noqa: E731
                lines.append(
                    f"| {r['業種']} | {r['窓_平均']:+.2f}{mark('窓')} | {r['窓_t']} | {r['寄り→引け_平均']:+.3f}{mark('寄り→引け')} | {r['寄り→引け_t']} | "
                    f"{r['寄り→引け_前半']:+.2f}/{r['寄り→引け_後半']:+.2f} | {r['その後4日_平均']:+.2f}{mark('その後4日')} | {r['その後4日_t']} | "
                    f"{r['その後4日_前半']:+.2f}/{r['その後4日_後半']:+.2f} |")
            lines.append("")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
