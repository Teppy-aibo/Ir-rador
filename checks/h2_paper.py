"""H2（決算の窓スイング）の紙トレードの成績を、決め事どおりに日足で付け直す（12/17 ユーザー「h2の紙トレの方はどうなってる？」）。
GitHub Actions の「heavy-check」から手動で動かす（--universe は使わない）。結果は Summary とログ。

決め事（H2）:
  入り: 合図の日（決算の窓の日）の翌営業日の寄り
  損切り: 終値が合図の日の安値を割ったら、翌営業日の寄りで売る
  手じまい: 入りから数えて14営業日目以降で、最初のSQ（第2金曜）の前営業日の引け（H2シグナル.gs の手じまい日と同じ）
  1R: 入り値 − 合図の日の安値（1株あたり）。コスト 0.1%。
  比べる: 同じ期間の TOPIX ETF(1306) を同額売った場合（紙の決め事 第2版）
"""
from __future__ import annotations

import argparse
import datetime as dt
import os

import pandas as pd

from week_flow import download

# (合図の日, コード, 名前, メモ)  合図＝daily_review の「H2_新しいシグナル」と memory の記録から
SIGNALS = [
    ("2026-11-10", "4064", "日本カーバイド", "大型以外＝紙"),
    ("2026-11-10", "4286", "CLHD", "大型以外＝紙"),
    ("2026-11-10", "7990", "グローブライド", "大型以外＝紙"),
    ("2026-11-11", "1960", "サンテック", "大型以外＝紙"),
    ("2026-11-11", "6794", "フォスター電機", "大型以外＝紙"),
    ("2026-11-11", "6965", "浜松ホトニクス", "大型以外＝紙"),
    ("2026-11-11", "9880", "イノテック", "大型以外＝紙"),
    ("2026-11-12", "1926", "ライト工業", "大型以外＝紙"),
    ("2026-11-12", "3107", "ダイワボウ", "大型以外＝紙"),
    ("2026-11-12", "4027", "テイカ", "大型以外＝紙・A外"),
    ("2026-11-18", "4972", "綜研化学", "大型以外＝紙"),
    ("2026-12-03", "4658", "日本空調サービス", "実弾100株（12/8に早めに手じまい）"),
    ("2026-12-07", "9678", "カナモト", "紙・決算月の外"),
    ("2026-12-11", "215A", "タイミー", "大型以外＝紙"),
    ("2026-12-16", "212A", "フィットイージー", "大型以外＝紙"),
    ("2026-12-16", "5218", "オハラ", "大型以外＝紙"),
]
COST = 0.1


def sq_days(start: dt.date, end: dt.date) -> list[dt.date]:
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        d = dt.date(y, m, 1)
        first_fri = d + dt.timedelta(days=(4 - d.weekday()) % 7)
        out.append(first_fri + dt.timedelta(days=7))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def one(sig: str, code: str, b: pd.DataFrame, bench: pd.DataFrame) -> dict:
    sd = pd.Timestamp(sig)
    if sd not in b.index:
        return dict(status="合図の日のデータなし")
    t = b.index.get_loc(sd)
    stop = float(b["low"].iloc[t])
    gap = (b["open"].iloc[t] / b["close"].iloc[t - 1] - 1) * 100
    row = dict(sig_close=float(b["close"].iloc[t]), stop=stop, gap=round(gap, 1))
    if t + 1 >= len(b):
        row.update(status="入り待ち（明日の寄り）")
        return row
    e = float(b["open"].iloc[t + 1])
    row.update(entry_day=b.index[t + 1].date(), entry=e)
    risk = e - stop
    if risk <= 0:
        row.update(status="寄りが損切りの値より下＝入らない")
        return row
    row["risk_pct"] = round(risk / e * 100, 1)
    days = b.index[t + 1:]
    # 手じまい予定日: 入りから14営業日目以降で最初の SQ（第2金曜）の前営業日（祝日は無視した概算）
    sq = next(q for q in sq_days(days[0].date(), days[0].date() + dt.timedelta(days=120))
              if len(pd.bdate_range(days[0], q - dt.timedelta(days=1))) >= 14)
    row["sq"] = sq
    exit_px = exit_day = reason = None
    for j in range(t + 1, len(b)):
        d = b.index[j].date()
        if d >= sq:
            break
        is_last = j + 1 < len(b) and b.index[j + 1].date() >= sq
        if b["close"].iloc[j] < stop:
            if j + 1 < len(b):
                exit_px, exit_day, reason = float(b["open"].iloc[j + 1]), b.index[j + 1].date(), "損切り（終値で安値割れ→翌朝の寄り）"
            else:
                exit_px, exit_day, reason = float(b["close"].iloc[j]), d, "損切りの合図（明日の寄りで売る・今日の終値で仮評価）"
            break
        if is_last:
            exit_px, exit_day, reason = float(b["close"].iloc[j]), d, "手じまい日（SQ前日）の引け"
            break
    if exit_px is None:
        exit_px, exit_day, reason = float(b["close"].iloc[-1]), b.index[-1].date(), "保有中（最新の終値で仮評価）"
    ret = (exit_px / e - 1) * 100 - COST
    r = (exit_px - e - e * COST / 100) / risk
    bo = bench["open"].reindex([b.index[t + 1]]).iloc[0]
    bc = bench["close"].reindex([pd.Timestamp(exit_day)]).iloc[0]
    idx = (bc / bo - 1) * 100 if pd.notna(bo) and pd.notna(bc) else float("nan")
    row.update(exit_day=exit_day, exit=exit_px, reason=reason, ret=round(ret, 2), R=round(r, 2),
               hedged_ret=round(ret - idx, 2), R_hedged=round(r - idx / 100 * e / risk, 2),
               status="終了" if reason.startswith(("損切り（", "手じまい")) else "保有中")
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    syms = sorted({f"{c}.T" for _, c, _, _ in SIGNALS} | {"1306.T"})
    data = download(syms, period="6mo")
    bench = data["1306.T"]
    rows = []
    for sig, code, name, memo in SIGNALS:
        b = data.get(f"{code}.T")
        r = dict(sig=sig, code=code, name=name, memo=memo)
        r.update(one(sig, code, b, bench) if b is not None else dict(status="データなし"))
        rows.append(r)
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(df.to_string())
    lines = ["## H2 紙トレードの付け直し", "", "```\n" + df.to_string(index=False) + "\n```", ""]
    done = df[df["status"] == "終了"]
    for label, part in (("終了", done), ("終了＋保有中の仮評価", df[df["status"].isin(["終了", "保有中"])])):
        if len(part):
            s = (f"{label}: {len(part)}件 勝ち{int((part['R'] > 0).sum())} 平均R {part['R'].mean():+.2f} "
                 f"合計R {part['R'].sum():+.2f} 平均% {part['ret'].mean():+.2f} "
                 f"TOPIX売り込み 平均R {part['R_hedged'].mean():+.2f}")
            print(s)
            lines.append("- " + s)
    out = os.environ.get("OUT_DIR", "out")
    os.makedirs(out, exist_ok=True)
    df.to_csv(f"{out}/h2_paper.csv", index=False, encoding="utf-8-sig")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
