"""高市政権の「戦略17分野」（国策テーマ）に絞って、テーマの回り方に優位性があるかを測る。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

テーマの銘柄: PayPay証券「戦略17分野」関連日本株（2026/2/9）の分野ごとの銘柄（大型・中型）。同じ銘柄が複数のテーマに入る。
テーマの騰落 = 銘柄の終値の騰落の単純平均（1日で±25%超はデータの段差として0）。
測り方は sector_rotation と同じ（結果を見て変えない）:
  相対 = テーマ − 17テーマの平均。重ならない1日・5日の期間。前半で学び後半で確かめる。
  A 主役の次（前半で決めた次のテーマを後半で持つ）、比べる: 主役を続けて持つ・最下位を持つ。
  B 連動の表（17テーマの今→次、過去だけで毎回作り直し）で上位3テーマ、比べる: 自分の今だけ。
期間は2つ:
  ① 6年（国策になる前も含めた、テーマとしての動きのクセ）
  ② 2025/10/6（自民党総裁選の翌営業日）から（高市トレードの期間。約300日しかないので参考）
あわせて、17テーマの銘柄の等しい重さの合計と TOPIX(1306) の比較を年ごとに出す（国策というだけで勝てたか）。
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

import sector_rotation as sr
from week_flow import OUT, download

THEMES = {
    "AI・半導体": ["6857", "8035", "6920", "7735", "6146", "6723", "9984", "6526", "6525", "6963"],
    "造船": ["7014", "7003", "7012", "7011"],
    "量子": ["9432", "6702", "6503", "6501", "6701"],
    "合成生物学・バイオ": ["4502", "4568", "4519", "2802", "3402", "3407"],
    "航空・宇宙": ["7011", "7013", "7012", "6965", "9735", "6503"],
    "サイバー": ["4704", "4307", "3778", "6702", "6701", "9433", "9434", "9432"],
    "コンテンツ": ["6758", "7974", "7832", "9697", "9766", "9684", "9602", "9468"],
    "フードテック": ["2802", "2897", "2269", "2931", "6326"],
    "資源エネルギー・GX": ["1605", "5020", "5019", "9519", "8088", "5401", "5411", "5406", "9531", "9532", "9503"],
    "国土強靱化": ["1801", "1812", "1803", "1802", "1925", "1928", "6301"],
    "創薬・先端医療": ["4502", "4519", "4568", "4503", "4523", "4543", "6869", "7733", "2413", "4901"],
    "核融合": ["6501", "6503", "6504", "7011", "7013", "5803", "6965"],
    "マテリアル": ["4063", "3436", "5713", "5726", "4004", "5706", "4188", "3402", "3407", "4005"],
    "港湾ロジ": ["9101", "9104", "9301", "9147", "9064", "9143"],
    "防衛": ["7011", "7012", "7013", "5631", "6701", "6503", "7270", "6301"],
    "情報通信": ["6701", "6702", "6754", "9433", "9432", "9434", "5803", "5801", "5802"],
    "海洋": ["1605", "9101", "9104", "9107", "7011"],
}
TAKAICHI_START = "2025-10-06"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    codes = sorted({c for v in THEMES.values() for c in v})
    syms = [f"{c}.T" for c in codes] + ["1306.T"]
    data = download(syms, "6y")
    for s in syms:
        if s not in data:
            data.update(download([s], "6y"))
    miss = [s for s in syms if s not in data]
    print("取れなかった記号:", miss)
    close = pd.DataFrame({c: data[f"{c}.T"]["close"] for c in codes if f"{c}.T" in data}).sort_index()
    r = close.pct_change(fill_method=None) * 100
    r = r.mask(r.abs() > 25, 0.0)
    keys = {f"T{i:02d}": name for i, name in enumerate(THEMES)}
    th = pd.DataFrame({k: r[[c for c in THEMES[n] if c in r]].mean(axis=1) for k, n in keys.items()})
    th = th.dropna(how="all")
    vol = pd.DataFrame(1, index=th.index, columns=th.columns)
    sr.SECTORS = keys  # 表の名前をテーマ名にする

    lines = ["# 国策17テーマの回り方", "", "テーマ=分野ごとの関連銘柄の単純平均。相対=テーマ−17テーマ平均。コスト=入れ替え1本ごと往復"
             f"{sr.COST}%（実際は個別株の売り買いが必要）。", ""]
    # 国策の合計 vs TOPIX
    allr = r[[c for c in codes if c in r]].mean(axis=1)
    tp = data["1306.T"]["close"].pct_change() * 100 if "1306.T" in data else None
    if tp is not None:
        both = pd.DataFrame({"国策17の合計": allr, "TOPIX(1306)": tp}).dropna()
        yr = both.groupby(both.index.year).apply(lambda x: ((1 + x / 100).prod() - 1) * 100).round(1)
        tk = both.loc[TAKAICHI_START:]
        tk_tot = (((1 + tk / 100).prod() - 1) * 100).round(1)
        lines += ["## 国策17テーマの銘柄の合計 vs TOPIX（年ごとの騰落%）", "", yr.to_markdown(), "",
                  f"2025/10/6〜今: 国策17 {tk_tot['国策17の合計']}% / TOPIX {tk_tot['TOPIX(1306)']}%", ""]
        th_tk = th.loc[TAKAICHI_START:]
        cum = (((1 + th_tk / 100).prod() - 1) * 100 - tk_tot["TOPIX(1306)"]).rename(index=keys).sort_values(ascending=False).round(1)
        lines += ["2025/10/6〜今のテーマごとの騰落（TOPIX比、%）:", "", cum.to_frame("TOPIX比").to_markdown(), ""]
    all_rows = []
    for wlabel, rr in (("① 6年", th), ("② 2025/10/6から", th.loc[TAKAICHI_START:])):
        for label, k in (("1日", 1), ("5日", 5)):
            rel = sr.periods(rr, vol.loc[rr.index], k)
            lines += [f"## {wlabel}・期間 {label}（{len(rel)}期間、後半は{rel.index[len(rel) // 2].date()}から）", ""]
            res, table = sr.test_transition(rel, k)
            b17, pred, _ = sr.test_leadlag(rel, k, own_only=False)
            bown, _, _ = sr.test_leadlag(rel, k, own_only=True)
            rows = res + [b17, bown]
            for x in rows:
                x["期間"] = f"{wlabel} {label}"
            all_rows += rows
            lines += [pd.DataFrame(rows).drop(columns=["期間"]).to_markdown(index=False), "",
                      "前半で数えた「主役 → 次に一番強かったテーマ」:", "",
                      table.to_markdown(index=False) if not table.empty else "(なし)", ""]
    pd.DataFrame(all_rows).to_csv(OUT / "theme_summary.csv", index=False)
    th.rename(columns=keys).to_csv(OUT / "theme_daily.csv")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
