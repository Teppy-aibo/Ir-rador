"""その日の朝に一番強い業種に絞って、5分足の25本線への押しで買う型を測る（12/21 ユーザー案）。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

先に決めた測り方（結果を見て変えない）:
  銘柄 = 東証17業種の大型株3銘柄ずつ（sector_drivers.py の BASKETS と同じ51銘柄）。Yahoo 5分足・取れる60日。
  ホット業種 = 判定の時刻（10:00、比べとして9:30）までの「前日終値→その時刻の値」の3銘柄平均が17業種で1位。
    比べ: 上位2業種・最下位の業種・全業種（業種で絞らない）。
  「低い」の基準は3通りを並べる: 5分25本線・5分75本線（線が5本前より上向き）・その日の寄り値（25本線が上向き）。
  押し目の合図（判定の時刻〜14:30 の5分足、基準ごとに1銘柄1日1回まで）:
    25本線（5分足終値の単純平均、日をまたいで続けて計算＝アプリと同じ）が5本前より上向き、
    1本前の終値が25本線の上、その足の安値が25本線以下まで押して、終値は25本線の上で引ける（切り返し）。
    11:25 の足（次が後場）・12:30 の足（後場寄り直後）・14:30 より後は合図にしない。
  入り = 合図の次の足の始値。損切り = 合図の足の安値（その足の値に触れたら安値で約定、下に始まったら始値）。
  出口 A = 引け（その日の最後の5分足の終値）。出口 B = 5分足の終値で25本線を割った足の終値（無ければ引け）。
  R = (出口−入り)÷(入り−損切り) − 往復コスト0.1%をRに直した分。損切り幅が値段の0.1%未満の合図は使わない。
  出口 C（比べ）= 損切りなしで引けまで持つ（損切り幅が狭すぎる影響を除いた、押し目の後の素の値動き。平均%で見る）。
  見るもの: 回数・平均R・t値・勝率・平均%・前半/後半（日付で半分）の平均R。
"""

from __future__ import annotations

import argparse
import math
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

SECTORS = {
    "1617": "食品", "1618": "エネルギー資源", "1619": "建設・資材", "1620": "素材・化学", "1621": "医薬品",
    "1622": "自動車・輸送機", "1623": "鉄鋼・非鉄", "1624": "機械", "1625": "電機・精密", "1626": "情報通信・サービス",
    "1627": "電力・ガス", "1628": "運輸・物流", "1629": "商社・卸売", "1630": "小売", "1631": "銀行",
    "1632": "金融（除く銀行）", "1633": "不動産",
}
BASKETS = {
    "1617": ["2914", "2502", "2802"], "1618": ["1605", "5020", "5019"], "1619": ["1801", "1812", "5201"],
    "1620": ["4063", "4452", "3407"], "1621": ["4502", "4568", "4519"], "1622": ["7203", "7267", "6902"],
    "1623": ["5401", "5713", "5802"], "1624": ["6301", "6367", "7011"], "1625": ["6758", "6501", "8035"],
    "1626": ["9432", "9433", "9984"], "1627": ["9501", "9503", "9531"], "1628": ["9020", "9022", "9101"],
    "1629": ["8058", "8031", "8001"], "1630": ["9983", "3382", "8267"], "1631": ["8306", "8316", "8411"],
    "1632": ["8766", "8591", "8604"], "1633": ["8801", "8802", "8830"],
}
OUT = Path(os.environ.get("OUT_DIR", "out"))
COST = 0.001


def get5m(codes: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    out: dict[str, pd.DataFrame] = {}
    syms = [f"{c}.T" for c in codes]
    for attempt in range(3):
        try:
            df = yf.download(syms, period="60d", interval="5m", progress=False, auto_adjust=False,
                             group_by="ticker", threads=True)
            break
        except Exception as e:  # noqa: BLE001
            print(f"取得失敗（{attempt + 1}回目）: {e}")
            time.sleep(10)
    else:
        return out
    for c, s in zip(codes, syms):
        if s not in df.columns.get_level_values(0):
            continue
        one = df[s][["Open", "High", "Low", "Close", "Volume"]].dropna()
        one = one[(one["Open"] > 0) & (one["Close"] > 0)].rename(columns=str.lower)
        idx = pd.to_datetime(one.index)
        idx = idx.tz_convert("Asia/Tokyo") if idx.tz is not None else idx.tz_localize("UTC").tz_convert("Asia/Tokyo")
        one.index = idx.tz_localize(None)
        if len(one) > 500:
            out[c] = one
    print(f"5分足 {len(out)}/{len(codes)} 銘柄")
    return out


def prep(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["date"] = d.index.normalize()
    d["hm"] = d.index.strftime("%H:%M")
    d["sma"] = d["close"].rolling(25).mean()
    d["sma_up"] = d["sma"] > d["sma"].shift(5)
    d["sma75"] = d["close"].rolling(75).mean()
    d["sma75_up"] = d["sma75"] > d["sma75"].shift(5)
    d["dopen"] = d.groupby("date")["open"].transform("first")
    last = d.groupby("date")["close"].last()
    d["prev_close"] = d["date"].map(last.shift(1))
    return d


def strength_at(d: pd.DataFrame, judge: str) -> pd.Series:
    """判定時刻の直前の足（9:55 / 9:25）の終値 ÷ 前日終値 − 1（%）。日付ごと。"""
    prev_bar = (pd.Timestamp(f"2000-01-01 {judge}") - pd.Timedelta(minutes=5)).strftime("%H:%M")
    x = d[d["hm"] == prev_bar]
    return pd.Series((x["close"] / x["prev_close"] - 1).values * 100, index=x["date"].values)


LINES = {"sma": ("5分25本線", "sma_up"), "sma75": ("5分75本線", "sma75_up"), "dopen": ("その日の寄り値", "sma_up")}


def trades_for_day(g: pd.DataFrame, judge: str, line: str = "sma") -> list[dict]:
    lcol, upcol = line, LINES[line][1]
    g = g.reset_index(drop=True)
    res = []
    for i in range(1, len(g) - 1):
        hm = g.at[i, "hm"]
        if hm < judge or hm > "14:30" or hm in ("11:25", "12:30"):
            continue
        sma, prev_sma = g.at[i, lcol], g.at[i - 1, lcol]
        if not (np.isfinite(sma) and np.isfinite(prev_sma) and g.at[i, upcol]):
            continue
        if not (g.at[i - 1, "close"] > prev_sma and g.at[i, "low"] <= sma < g.at[i, "close"]):
            continue
        stop = g.at[i, "low"]
        entry = g.at[i + 1, "open"]
        if entry <= stop or (entry - stop) / entry < 0.001:
            break  # その日の最初の合図だけ使う（使えない合図でも1回と数える）
        risk = entry - stop
        out = {}
        for mode in ("A", "B", "C"):
            exit_px = None
            for j in range(i + 1, len(g) if mode != "C" else i + 1):
                if g.at[j, "open"] <= stop:
                    exit_px = g.at[j, "open"]
                    break
                if g.at[j, "low"] <= stop:
                    exit_px = stop
                    break
                if mode == "B" and np.isfinite(g.at[j, "sma"]) and g.at[j, "close"] < g.at[j, "sma"]:
                    exit_px = g.at[j, "close"]
                    break
            if exit_px is None:
                exit_px = g.at[len(g) - 1, "close"]
            out[mode] = exit_px
        for mode, px in out.items():
            res.append({"line": LINES[line][0], "hm": hm, "entry": entry, "stop": stop, "mode": mode, "exit": px,
                        "R": (px - entry) / risk - COST * entry / risk,
                        "pct": (px / entry - 1) * 100 - COST * 100})
        break
    return res


def t_of(x: pd.Series) -> float:
    x = x.dropna()
    if len(x) < 3 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")  # heavy-check の形に合わせるだけ（使わない）
    ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    members = sorted({m for v in BASKETS.values() for m in v})
    raw = get5m(members)
    data = {c: prep(df) for c, df in raw.items()}
    days = sorted({d for df in data.values() for d in df["date"].unique()})
    days = days[1:]  # 前日終値が要るので最初の日は使わない
    split = days[len(days) // 2]
    print(f"期間 {pd.Timestamp(days[0]).date()}〜{pd.Timestamp(days[-1]).date()}（{len(days)}日）、前半/後半の境 {pd.Timestamp(split).date()}")

    all_tr = []
    for judge in ("10:00", "09:30"):
        st = {c: strength_at(df, judge) for c, df in data.items()}
        sec = pd.DataFrame({k: pd.DataFrame({m: st[m] for m in BASKETS[k] if m in st}).mean(axis=1, skipna=True)
                            for k in SECTORS})
        cnt = pd.DataFrame({k: pd.DataFrame({m: st[m] for m in BASKETS[k] if m in st}).count(axis=1)
                            for k in SECTORS})
        sec = sec.where(cnt >= 2)
        rank = sec.rank(axis=1, ascending=False)
        nsec = sec.notna().sum(axis=1)
        for c, df in data.items():
            k = next(kk for kk, v in BASKETS.items() if c in v)
            for d, g in df.groupby("date"):
                if d not in rank.index or d < days[0] or not np.isfinite(rank.at[d, k]):
                    continue
                r = rank.at[d, k]
                for t in [t for ln in LINES for t in trades_for_day(g, judge, ln)]:
                    t.update({"judge": judge, "code": c, "sector": SECTORS[k], "date": pd.Timestamp(d).date(),
                              "rank": int(r), "last": int(r) == int(nsec.at[d]),
                              "sec_ret": round(float(sec.at[d, k]), 2), "half": "前半" if d < split else "後半"})
                    all_tr.append(t)
    tr = pd.DataFrame(all_tr)
    tr.to_csv(OUT / "hot_sector_dip_trades.csv", index=False, encoding="utf-8-sig")

    groups = [("1位の業種（ホット）", lambda x: x["rank"] == 1), ("上位2業種", lambda x: x["rank"] <= 2),
              ("1位で業種平均+1%以上", lambda x: (x["rank"] == 1) & (x["sec_ret"] >= 1)),
              ("最下位の業種", lambda x: x["last"]), ("全業種（絞らない）", lambda x: x["rank"] >= 1)]
    rows = []
    for judge in ("10:00", "09:30"):
      for lname in [v[0] for v in LINES.values()]:
        for mode, mname in (("A", "引けまで"), ("B", "25本線割れで降りる"), ("C", "損切りなし引けまで")):
            base = tr[(tr["judge"] == judge) & (tr["mode"] == mode) & (tr["line"] == lname)]
            for gname, f in groups:
                x = base[f(base)]
                rows.append({"判定": judge, "低いの基準": lname, "出口": mname, "絞り方": gname, "回数": len(x),
                             "平均R": round(x["R"].mean(), 3) if len(x) else np.nan, "t": round(t_of(x["R"]), 2),
                             "勝率%": round((x["R"] > 0).mean() * 100, 1) if len(x) else np.nan,
                             "平均%": round(x["pct"].mean(), 3) if len(x) else np.nan,
                             "前半R": round(x[x["half"] == "前半"]["R"].mean(), 3),
                             "後半R": round(x[x["half"] == "後半"]["R"].mean(), 3)})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "hot_sector_dip_summary.csv", index=False, encoding="utf-8-sig")
    print(tab.to_string(index=False))
    hot = tr[(tr["judge"] == "10:00") & (tr["mode"] == "A") & (tr["rank"] == 1) & (tr["line"] == "5分25本線")]
    print("\n10:00の1位の業種（日ごとの業種と回数）:")
    print(hot.groupby(["date", "sector"]).size().to_string())
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## ホット業種の押し目買い（5分足25本線）\n\n")
            f.write(f"期間 {pd.Timestamp(days[0]).date()}〜{pd.Timestamp(days[-1]).date()}（{len(days)}日）\n\n")
            try:
                f.write(tab.to_markdown(index=False))
            except ImportError:
                f.write("```\n" + tab.to_string(index=False) + "\n```")
            f.write("\n")


if __name__ == "__main__":
    main()
